import numpy as np

from tests.conftest import make_result
from xray.checks import check_regulation, data_quality_notes
from xray.constants import LIMITS_2025


def test_tv03_net_deploy_5mj_triggers_soc_warning():
    """TV-03: a crafted lap with 5 MJ net deployment triggers the state-of-charge warning."""
    p = np.r_[np.full(143, 350.0), np.zeros(50)]  # 143 * 0.1 s * 350 kW = 5.005 MJ
    w = check_regulation(make_result(p))
    assert len(w) == 1
    assert "state-of-charge" in w[0] and "braking harvest is not observed" in w[0].lower()


def test_consistent_lap_no_warning(tv01_result):
    assert check_regulation(tv01_result) == []


def test_harvest_above_9mj_warns():
    p = np.r_[np.full(400, -250.0), np.full(10, 350.0)]  # 10 MJ harvested
    w = check_regulation(make_result(p))
    assert any("recovery limit" in s for s in w)


def test_bounds_violation_is_reported_as_bug():
    p = np.full(10, 500.0)  # impossible after clipping: simulate a bug
    w = check_regulation(make_result(p))
    assert any(s.startswith("BUG") for s in w)


def test_era_specific_limits():
    p = np.full(110, 120.0)  # 1.32 MJ deploy, 2025 era: fine for SoC
    assert check_regulation(make_result(p), LIMITS_2025) == []


def test_no_note_without_pre_brake_harvest():
    assert data_quality_notes(make_result(np.full(20, 100.0))) == []
