"""Offline tests of the lap filters (EX-DAT-04) using a hand-built FastF1 Laps table."""

import pandas as pd
import pytest

fastf1 = pytest.importorskip("fastf1")
from fastf1.core import Laps  # noqa: E402

from xray.data import valid_laps  # noqa: E402

td = pd.to_timedelta


@pytest.fixture
def laps():
    df = pd.DataFrame(
        {
            "Driver": ["AAA", "AAA", "AAA", "AAA", "AAA", "BBB"],
            "LapNumber": [1, 2, 3, 4, 5, 1],
            "LapTime": td([80.0, 79.0, 78.0, None, 77.0, 78.5], unit="s"),
            "PitInTime": td([None] * 6),
            "PitOutTime": td([10.0, None, None, None, None, None], unit="s"),
            "Deleted": [False, False, True, False, False, False],
            "TrackStatus": ["1", "1", "1", "1", "14", "12"],
        }
    )
    return Laps(df)


def test_valid_laps_filters(laps):
    v = valid_laps(laps)
    # lap 1 out-lap, lap 3 deleted, lap 4 no time, lap 5 SC (4), BBB lap 1 yellow (2)
    assert list(zip(v["Driver"], v["LapNumber"], strict=True)) == [("AAA", 2)]
