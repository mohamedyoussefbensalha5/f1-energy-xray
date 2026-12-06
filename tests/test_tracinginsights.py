"""Offline tests of the TracingInsights adapter on a tiny hand-built session."""

import json

import numpy as np
import pytest

from xray import tracinginsights as ti
from xray.data import SessionUnavailableError
from xray.physics import compute_energy_xray, energy_summary


def _write_driver(root, drv, laps, lap_tel, ahead_m=None):
    d = root / drv
    d.mkdir(parents=True)
    n = len(laps["lap"])
    base = {
        "team": ["Team X"] * n,
        "pin": ["None"] * n,
        "pout": ["None"] * n,
        "del": [False] * n,
        "status": ["1"] * n,
        "ff1G": [False] * n,
        "qs": ["Q1"] * n,
    }
    (d / "laptimes.json").write_text(json.dumps({**base, **laps}))
    for lap, raw in lap_tel.items():
        t = raw["Time"].dt.total_seconds().tolist()
        tel = {
            "time": t,
            "distance": raw["Distance"].tolist(),
            "speed": raw["Speed"].tolist(),
            "throttle": raw["Throttle"].tolist(),
            "brake": raw["Brake"].astype(int).tolist(),
            "gear": raw["nGear"].tolist(),
            "rpm": raw["RPM"].tolist(),
            "x": (raw["X"] * 10).tolist(),
            "y": (raw["Y"] * 10).tolist(),
            "DistanceToDriverAhead": [ahead_m if ahead_m is not None else "None"] * len(t),
        }
        (d / f"{lap}_tel.json").write_text(json.dumps({"tel": tel}))


@pytest.fixture
def ti_root(tmp_path, tv01_lap):
    ses = tmp_path / "2026" / "Test Grand Prix" / "Qualifying"
    raw = tv01_lap.raw
    # AAA: lap 1 out-lap, lap 2 valid (car 20 m ahead -> not clean), lap 3 valid & clean,
    #      lap 4 deleted (fastest), lap 5 under yellow.
    _write_driver(
        ses,
        "AAA",
        {
            "lap": [1, 2, 3, 4, 5],
            "time": [95.0, 80.00, 80.10, 79.0, 79.5],
            "pout": [10.0, "None", "None", "None", "None"],
            "del": [False, False, False, True, False],
            "status": ["1", "1", "1", "1", "12"],
        },
        {2: raw, 3: raw},
        ahead_m=20.0,
    )
    # lap 3 telemetry of AAA rewritten as clean air
    _write_driver(ses, "BBB", {"lap": [1], "time": [81.0]}, {1: raw})
    tel3 = json.loads((ses / "AAA" / "3_tel.json").read_text())
    tel3["tel"]["DistanceToDriverAhead"] = ["None"] * len(tel3["tel"]["time"])
    (ses / "AAA" / "3_tel.json").write_text(json.dumps(tel3))
    (ses / "drivers.json").write_text("{}")
    return tmp_path


def test_load_and_filters(ti_root):
    ses = ti.load_ti_session(2026, "Test Grand Prix", "Q", root=ti_root, fetch=False)
    assert ses.session == "Qualifying" and len(ses.laps) == 6
    v = ti.valid_laps(ses.laps)
    assert sorted(zip(v["Driver"], v["LapNumber"], strict=True)) == [
        ("AAA", 2),
        ("AAA", 3),
        ("BBB", 1),
    ]
    assert ti.rank_drivers(ses) == ["AAA", "BBB"]


def test_clean_air_preference_and_attrs(ti_root):
    ses = ti.load_ti_session(2026, "Test Grand Prix", "Q", root=ti_root, fetch=False)
    tel = ti.get_lap_telemetry(ses, "AAA")
    a = tel.attrs
    assert (a["lap_number"], a["fastest_lap_number"], a["clean_air"]) == (3, 2, True)
    assert a["fastest_lap_time_s"] == 80.0 and "TracingInsights" in a["source"]
    tel_fast = ti.get_lap_telemetry(ses, "AAA", prefer_clean_air=False)
    assert tel_fast.attrs["lap_number"] == 2 and tel_fast.attrs["clean_air"] is False
    with pytest.raises(SessionUnavailableError):
        ti.get_lap_telemetry(ses, "AAA", lap=4)  # deleted lap


def test_adapter_output_runs_through_pipeline(ti_root, tv01_lap, cfg):
    ses = ti.load_ti_session(2026, "Test Grand Prix", "Q", root=ti_root, fetch=False)
    tel = ti.get_lap_telemetry(ses, "BBB")
    assert np.allclose(tel["X"].to_numpy(), tv01_lap.raw["X"].to_numpy())  # 1/10 m -> m
    df = compute_energy_xray(tel, cfg, monte_carlo=False)
    assert energy_summary(df).deployed_mj == pytest.approx(4.20, rel=0.05)


def test_missing_session(tmp_path):
    with pytest.raises(SessionUnavailableError):
        ti.load_ti_session(2026, "Nowhere Grand Prix", "Q", root=tmp_path, fetch=False)


def test_session_folder_mapping():
    assert ti.session_folder("q") == "Qualifying"
    assert ti.session_folder("FP2") == "Practice 2"
    assert ti.session_folder("Sprint Qualifying") == "Sprint Qualifying"
