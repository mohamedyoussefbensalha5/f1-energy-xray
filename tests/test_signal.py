import numpy as np
import pandas as pd
import pytest

from xray.constants import RESAMPLE_DT_S, SG_POLYORDER, SG_WINDOW_S
from xray.signal import (
    brake_edge_mask,
    raw_nyquist_hz,
    resample_lap,
    sg_cutoff_hz,
    sg_window_points,
    smooth_speed,
    time_seconds,
)


def test_window_points_odd():
    assert sg_window_points(SG_WINDOW_S, RESAMPLE_DT_S) == 15
    assert sg_window_points(1.4, 0.1) == 15  # 14 -> forced odd
    assert sg_window_points(0.1, 0.1, polyorder=2) == 3


def test_sg_cutoff_ex_sig_03(tv01_lap):
    """EX-SIG-03: 0.6 < f_c < 0.85 Hz and below the raw-data Nyquist frequency."""
    w = sg_window_points(SG_WINDOW_S, RESAMPLE_DT_S)
    fc = sg_cutoff_hz(w, SG_POLYORDER, 1.0 / RESAMPLE_DT_S)
    assert 0.6 < fc < 0.85
    assert abs(fc - 0.72) < 0.01
    assert fc < raw_nyquist_hz(tv01_lap.raw["Time"])


def test_resample_uniform_grid_and_dedup(tv01_lap):
    raw = tv01_lap.raw
    assert raw["Time"].duplicated().any()  # factory emulates a repeated timestamp
    rs = resample_lap(raw)
    assert np.allclose(np.diff(rs["t"]), RESAMPLE_DT_S)
    assert rs["dist"].is_monotonic_increasing
    assert {"x", "y", "ngear", "rpm"} <= set(rs.columns)


def test_brake_resampling_binary_ex_sig_05(tv01_lap):
    """EX-SIG-05: resampled brake contains only 0/1, for both methods."""
    for method in ("nearest", "zoh"):
        rs = resample_lap(tv01_lap.raw, discrete_method=method)
        assert set(np.unique(rs["brake"])) <= {0, 1}
        assert rs["brake"].max() == 1


def test_resample_errors():
    with pytest.raises(KeyError):
        resample_lap(pd.DataFrame({"Time": [0, 1]}))
    df = pd.DataFrame(
        {
            "Time": [0.0, 1.0],
            "Distance": [0, 1],
            "Speed": [1, 1],
            "Throttle": [0, 0],
            "Brake": [0, 0],
        }
    )
    with pytest.raises(ValueError):
        resample_lap(df)
    with pytest.raises(ValueError):
        resample_lap(df, discrete_method="linear")


def test_time_seconds_numeric_and_timedelta():
    assert np.allclose(time_seconds(pd.to_timedelta([0, 0.5], unit="s")), [0, 0.5])
    assert np.allclose(time_seconds(np.array([1.0, 2.0])), [1, 2])


def test_smooth_speed_derivative_exact_on_parabola():
    dt = 0.1
    t = np.arange(0, 10, dt)
    v_ms = 50 + 3 * t + 0.1 * t**2
    v, a = smooth_speed(v_ms * 3.6, dt)
    assert np.allclose(v, v_ms)
    assert np.allclose(a, 3 + 0.2 * t)


def test_smooth_speed_adaptive():
    dt = 0.1
    v = np.r_[np.linspace(300, 320, 50), np.linspace(320, 120, 30)]
    brake = np.r_[np.zeros(50), np.ones(30)]
    _, a_fixed = smooth_speed(v, dt)
    _, a_adapt = smooth_speed(v, dt, brake=brake, adaptive=True)
    mask = brake_edge_mask(brake, dt)
    assert mask.sum() > 0 and not np.allclose(a_fixed[mask], a_adapt[mask])
    assert np.allclose(a_fixed[~mask], a_adapt[~mask])
    # Just before the brake edge the short window tracks the true (small) accel better.
    true_pre = (20 / 3.6) / (49 * dt)
    assert abs(a_adapt[47] - true_pre) < abs(a_fixed[47] - true_pre)
    with pytest.raises(ValueError):
        smooth_speed(v, dt, adaptive=True)
    with pytest.raises(ValueError):
        smooth_speed(v[:5], dt)


def test_frozen_telemetry_is_flagged(tv01_lap):
    """A frozen speed channel ending in an impossible jump is flagged (real-data artifact)."""
    from xray.signal import implausible_mask

    raw = tv01_lap.raw.copy()
    assert not implausible_mask(raw).any()  # clean synthetic lap: nothing flagged
    t = raw["Time"].dt.total_seconds()
    frozen = (t > 23.5) & (t < 26.5)
    raw.loc[frozen, "Speed"] = raw.loc[frozen, "Speed"].iloc[0]  # channel freezes, then jumps
    m = implausible_mask(raw)
    assert m[frozen.to_numpy()].all()
    assert m.sum() < frozen.sum() + 4


def test_frozen_segment_excluded_and_reported(tv01_lap, cfg):
    from xray.checks import data_quality_notes
    from xray.physics import compute_energy_xray

    raw = tv01_lap.raw.copy()
    t = raw["Time"].dt.total_seconds()
    frozen = (t > 23.5) & (t < 26.5)
    raw.loc[frozen, "Speed"] = raw.loc[frozen, "Speed"].iloc[0]
    df = compute_energy_xray(raw, cfg, monte_carlo=False)
    seg = df[(df["t"] > 23.7) & (df["t"] < 25.0)]  # full-throttle harvest, frozen speed
    assert seg["p_elec_kw"].isna().all()
    assert df.attrs["implausible_s"] > 2.5
    assert any("implausible" in n for n in data_quality_notes(df))


def test_hard_braking_jitter_not_flagged():
    """Real Monza T1 braking (ANT, 2026 Q): one jittery sample pair reads -62 m/s^2 but
    nothing is frozen, so it must not be flagged."""
    from xray.signal import implausible_mask

    t = [8.60, 8.68, 8.80, 8.88, 9.04, 9.08, 9.24, 9.50, 9.56, 9.74, 9.88]
    v = [320.0, 317.13, 313.0, 308.22, 299.0, 292.23, 266.0, 208.09, 195.0, 178.6, 166.0]
    raw = pd.DataFrame({"Time": pd.to_timedelta(t, unit="s"), "Speed": v})
    assert not implausible_mask(raw).any()
    raw.loc[4, "Speed"] = 299.0 + 120.0  # a single 10+ g spike is impossible on its own
    assert implausible_mask(raw).any()


def test_frozen_until_lap_end_with_invalid_throttle_is_flagged(tv01_lap):
    """Real Suzuka 2026 Q artifact (ANT): channels freeze at 189 km/h, throttle 104 %, brake on,
    until the end of the lap: there is no final jump, but throttle > 100 % is invalid."""
    from xray.signal import implausible_mask

    raw = tv01_lap.raw.copy()
    t = raw["Time"].dt.total_seconds()
    frozen = t > 18.0
    raw.loc[frozen, "Speed"] = raw.loc[frozen, "Speed"].iloc[0]
    raw.loc[frozen, "Throttle"] = 104.0
    m = implausible_mask(raw)
    assert m[frozen.to_numpy()].all()
    assert not m[(t < 17.5).to_numpy()].any()


def test_throttle_above_100_with_moving_speed_flags_only_that_sample():
    from xray.signal import implausible_mask

    t = [0.0, 0.25, 0.5, 0.75, 1.0]
    raw = pd.DataFrame(
        {
            "Time": pd.to_timedelta(t, unit="s"),
            "Speed": [200.0, 202, 204, 206, 208],
            "Throttle": [100.0, 100, 104, 100, 100],
        }
    )
    assert list(implausible_mask(raw)) == [False, False, True, False, False]


def test_incomplete_lap_is_reported(tv01_lap, cfg):
    from xray.checks import data_quality_notes
    from xray.physics import compute_energy_xray, energy_summary

    raw = tv01_lap.raw.copy()
    t = raw["Time"].dt.total_seconds()
    frozen = t > 18.0  # ~40 % of the 29.5 s lap
    raw.loc[frozen, "Speed"] = raw.loc[frozen, "Speed"].iloc[0]
    raw.loc[frozen, "Throttle"] = 104.0
    df = compute_energy_xray(raw, cfg, monte_carlo=False)
    assert 55 < energy_summary(df).valid_data_pct < 65
    assert data_quality_notes(df)[0].startswith("INCOMPLETE LAP")
    clean = compute_energy_xray(tv01_lap.raw, cfg, monte_carlo=False)
    assert energy_summary(clean).valid_data_pct == 100.0
