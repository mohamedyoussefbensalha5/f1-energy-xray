import numpy as np
import pytest

from tests.conftest import phase_slice
from xray.constants import LIMITS_2025, LIMITS_2026, limits_for_year
from xray.physics import (
    OUTPUT_COLUMNS,
    STATE_BRAKE_PART,
    STATE_DEPLOY,
    STATE_HARVEST_FT,
    STATE_ICE_ONLY,
    BoundsViolationError,
    assert_within_bounds,
    battery_cut_points,
    classify_states,
    compute_energy_xray,
    energy_summary,
    full_throttle_mask,
    mguk_power_kw,
    wheel_power_kw,
)


def test_output_columns(tv01_result):
    assert list(tv01_result.columns[: len(OUTPUT_COLUMNS)]) == OUTPUT_COLUMNS
    assert "p_wheel_kw" in tv01_result.columns


def test_tv01_known_truth_deploy(tv01_lap, tv01_result):
    """TV-01: deploy median within +/-5 % of 350 kW, energy within +/-5 % of 4.20 MJ."""
    dep = phase_slice(tv01_result, tv01_lap, "deploy")
    assert np.nanmedian(dep["p_elec_kw"]) == pytest.approx(350.0, rel=0.05)
    assert tv01_lap.true_energy_mj("deploy") == pytest.approx(4.20, rel=1e-6)
    kpi = energy_summary(tv01_result)
    assert kpi.deployed_mj == pytest.approx(4.20, rel=0.05)
    assert kpi.deployed_p10_mj <= kpi.deployed_mj <= kpi.deployed_p90_mj


def test_tv01_ice_only_phase(tv01_lap, tv01_result):
    """TV-01: median |P_K| < 10 kW during the ICE-only phase."""
    ice = phase_slice(tv01_result, tv01_lap, "ice_only")
    assert abs(np.nanmedian(ice["p_elec_kw"])) < 10.0


def test_tv01_harvest_phase_median(tv01_lap, tv01_result):
    harv = phase_slice(tv01_result, tv01_lap, "harvest")
    assert np.nanmedian(harv["p_elec_kw"]) == pytest.approx(-120.0, rel=0.10)


def test_known_limitation_pre_braking_harvest_overestimated(tv01_lap, tv01_result):
    """Documented limitation: the harvest just before braking is over-estimated.

    The prototype gave ~0.48 vs 0.36 MJ. This test pins the bias (so it is not
    silently "fixed" by fudging) and checks that it is reported to the user.
    """
    from xray.checks import data_quality_notes

    truth = tv01_lap.true_energy_mj("harvest")
    est = energy_summary(tv01_result).harvested_ft_mj
    assert truth == pytest.approx(0.36)
    assert 1.15 * truth < est < 1.6 * truth
    kpi = energy_summary(tv01_result)
    assert kpi.harvested_ft_pre_brake_mj > 0.0
    notes = data_quality_notes(tv01_result)
    assert any("over-estimated" in n for n in notes)


def test_tv02_bounds_extreme_inputs():
    """TV-02: extreme inputs never give P_K outside [-250, +350] kW."""
    rng = np.random.default_rng(1)
    v = rng.uniform(0.1, 120, 5000)
    a = rng.uniform(-60, 60, 5000)
    pw = wheel_power_kw(v, a, 778, 1.18, rng.uniform(0.1, 3, 5000), 0.012)
    p = mguk_power_kw(pw, 0.92, 400, np.ones(5000, bool), LIMITS_2026)
    assert np.nanmin(p) >= -250.0 and np.nanmax(p) <= 350.0
    assert np.nanmin(p) == -250.0 and np.nanmax(p) == 350.0  # clipping is active
    assert_within_bounds(p)


def test_bounds_assertion_raises():
    with pytest.raises(BoundsViolationError):
        assert_within_bounds(np.array([0.0, 400.0]))
    with pytest.raises(BoundsViolationError):
        assert_within_bounds(np.array([-300.0]))
    assert_within_bounds(np.array([np.nan, 0.0]))


def test_lower_bound_is_superclip_not_deploy_limit():
    p = mguk_power_kw(np.array([-1000.0]), 0.92, 400, np.array([True]), LIMITS_2026)
    assert p[0] == -250.0


def test_era_limits_by_year():
    assert limits_for_year(2026) is LIMITS_2026
    assert limits_for_year(2025) is LIMITS_2025
    p = mguk_power_kw(
        np.array([2000.0, -2000.0]), 0.92, 560, np.array([True, True]), limits_for_year(2024)
    )
    assert list(p) == [120.0, -120.0]


def test_nan_off_full_throttle():
    ft = full_throttle_mask(np.array([100, 97, 100]), np.array([0, 0, 1]))
    assert list(ft) == [True, False, False]
    p = mguk_power_kw(np.array([500.0, 500.0, 500.0]), 0.92, 400, ft)
    assert np.isfinite(p[0]) and np.isnan(p[1]) and np.isnan(p[2])


def test_classify_states():
    s = classify_states(np.array([100.0, 10.0, -10.0, -100.0, np.nan, 30.0]))
    assert list(s) == [
        STATE_DEPLOY,
        STATE_ICE_ONLY,
        STATE_ICE_ONLY,
        STATE_HARVEST_FT,
        STATE_BRAKE_PART,
        STATE_ICE_ONLY,
    ]


def test_state_fractions_sum_to_100(tv01_result):
    k = energy_summary(tv01_result)
    assert k.pct_deploy + k.pct_ice_only + k.pct_harvest_ft + k.pct_brake_part == pytest.approx(
        100.0
    )
    assert k.to_dict()["lap_time_s"] == pytest.approx(29.5)


def test_cut_point_near_end_of_deploy(tv01_lap, tv01_result):
    """EX-MOD-05: one cut detected near the end of the deploy phase."""
    cuts = battery_cut_points(tv01_result)
    end = tv01_lap.truth.loc[tv01_lap.truth["phase"] == "deploy", "dist"].iloc[-1]
    assert len(cuts) == 1
    assert abs(cuts[0] - end) < 100.0


def test_cut_points_merged_within_150m():
    """EX-MOD-05: two cuts 100 m apart are merged; 200 m apart are kept."""
    import pandas as pd

    def frame(gap_m):
        d = np.arange(0, 1000, 10.0)
        st = np.full(d.size, STATE_DEPLOY, dtype=object)
        st[(d >= 300) & (d < 300 + gap_m - 50)] = STATE_ICE_ONLY  # first cut at 300 m
        st[d >= 300 + gap_m] = STATE_HARVEST_FT  # second cut at 300 + gap
        return pd.DataFrame({"dist": d, "v": np.full(d.size, 300.0), "state": st})

    assert list(battery_cut_points(frame(100))) == [300.0]
    assert list(battery_cut_points(frame(200))) == [300.0, 500.0]


def test_cut_points_ignore_low_speed():
    import pandas as pd

    st = np.array([STATE_DEPLOY, STATE_ICE_ONLY], dtype=object)
    df = pd.DataFrame({"dist": [0.0, 10.0], "v": [200.0, 200.0], "state": st})
    assert battery_cut_points(df).size == 0


def test_no_monte_carlo_band_equals_estimate(tv01_lap, cfg):
    df = compute_energy_xray(tv01_lap.raw, cfg, monte_carlo=False)
    assert df.attrs["mc"] is None
    assert np.array_equal(df["p_lo_kw"].to_numpy(), df["p_elec_kw"].to_numpy(), equal_nan=True)
    assert np.isnan(energy_summary(df).deployed_p10_mj)


def test_adaptive_pipeline_runs(tv01_lap, cfg):
    df = compute_energy_xray(tv01_lap.raw, cfg, adaptive=True, monte_carlo=False)
    assert df.attrs["adaptive"] is True
    assert energy_summary(df).deployed_mj == pytest.approx(4.20, rel=0.05)
