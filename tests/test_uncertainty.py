import time

import numpy as np
import pytest

from xray.physics import compute_energy_xray, full_throttle_mask
from xray.signal import resample_lap, smooth_speed
from xray.uncertainty import run_monte_carlo, sample_parameters, sensitivity


@pytest.fixture(scope="module")
def signals(tv01_lap):
    rs = resample_lap(tv01_lap.raw)
    v, a = smooth_speed(rs["v_kmh"].to_numpy())
    return v, a, full_throttle_mask(rs["throttle"], rs["brake"])


def test_tv04_reproducible_same_seed(signals, cfg):
    """TV-04: same seed -> identical arrays; different seed -> different."""
    r1 = run_monte_carlo(*signals, cfg, seed=0)
    r2 = run_monte_carlo(*signals, cfg, seed=0)
    r3 = run_monte_carlo(*signals, cfg, seed=1)
    assert np.array_equal(r1.p_quantiles_kw, r2.p_quantiles_kw, equal_nan=True)
    assert np.array_equal(r1.deployed_mj, r2.deployed_mj)
    assert not np.array_equal(r1.deployed_mj, r3.deployed_mj)


def test_sample_ranges(cfg):
    p = sample_parameters(cfg, 2000, 0)
    assert p["mass_kg"].min() >= cfg.mass_kg - 8 and p["mass_kg"].max() <= cfg.mass_kg + 12
    assert p["cda_m2"].min() >= 0.85 * cfg.cda_m2 - 1e-12
    assert p["cda_m2"].max() <= 1.15 * cfg.cda_m2 + 1e-12
    assert np.ptp(p["p_ice_kw"]) <= 50 and np.ptp(p["eta_drive"]) <= 0.06


def test_quantiles_ordered_and_bounded(signals, cfg):
    r = run_monte_carlo(*signals, cfg)
    q = r.p_quantiles_kw
    ok = np.isfinite(q[0])
    assert np.all(q[0, ok] <= q[1, ok]) and np.all(q[1, ok] <= q[2, ok])
    assert np.nanmin(q) >= -250 and np.nanmax(q) <= 350
    assert r.deployed_mj.shape == (cfg.mc_n,)
    assert r.deployed_mj_q[0] < r.deployed_mj_q[1] < r.deployed_mj_q[2]
    # The truth (4.20 MJ) lies inside the 80 % interval.
    assert r.deployed_mj_q[0] < 4.20 < r.deployed_mj_q[2]


def test_mc_fast_enough_ex_nf_01(tv01_lap, cfg):
    t0 = time.perf_counter()
    compute_energy_xray(tv01_lap.raw, cfg, mc_n=300)
    assert time.perf_counter() - t0 < 10.0


def test_sensitivity_order_ex_inc_05(cfg):
    """EX-INC-05: CdA (~+/-53 kW) > P_ICE (+/-25) > eta (~+/-16) > mass (~+/-2)."""
    s = sensitivity(cfg, v_kmh=300.0, a=2.0)
    assert list(s["parameter"]) == ["CdA", "P_ICE", "eta", "mass"]
    half = dict(zip(s["parameter"], s["span_kw"] / 2, strict=True))
    assert half["CdA"] == pytest.approx(53, abs=2)
    assert half["P_ICE"] == pytest.approx(25, abs=0.1)
    assert half["eta"] == pytest.approx(16, abs=1.5)
    assert half["mass"] == pytest.approx(2, abs=1)
