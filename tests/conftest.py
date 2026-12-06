"""Synthetic lap factory (forward simulation) shared by the tests."""

from __future__ import annotations

from collections.abc import Callable

import matplotlib
import numpy as np
import pandas as pd
import pytest

matplotlib.use("Agg")

from xray.config import VehicleConfig, load_config  # noqa: E402
from xray.physics import compute_energy_xray  # noqa: E402
from xray.synthetic import Phase, SyntheticLap, default_profile, simulate_lap  # noqa: E402


@pytest.fixture(scope="session")
def cfg() -> VehicleConfig:
    return load_config()


@pytest.fixture(scope="session")
def lap_factory(cfg: VehicleConfig) -> Callable[..., SyntheticLap]:
    """Return ``make(profile=None, **kwargs) -> SyntheticLap`` using the nominal car."""

    def make(profile: list[Phase] | None = None, **kwargs) -> SyntheticLap:
        return simulate_lap(cfg, profile or default_profile(), **kwargs)

    return make


@pytest.fixture(scope="session")
def tv01_lap(lap_factory) -> SyntheticLap:
    """TV-01 profile: 12 s @ +350 kW, ICE only, 3 s @ -120 kW, braking."""
    return lap_factory()


@pytest.fixture(scope="session")
def tv01_result(tv01_lap: SyntheticLap, cfg: VehicleConfig) -> pd.DataFrame:
    return compute_energy_xray(tv01_lap.raw, cfg)


def phase_slice(result: pd.DataFrame, lap: SyntheticLap, name: str) -> pd.DataFrame:
    a, b = lap.phases[name]
    return result[(result["t"] >= a) & (result["t"] < b)]


def make_result(p_kw: np.ndarray, v_kmh: float = 300.0, dt: float = 0.1) -> pd.DataFrame:
    """Build a minimal X-ray result frame from a P_K trace (for check tests)."""
    from xray.physics import classify_states

    n = len(p_kw)
    df = pd.DataFrame(
        {
            "t": np.arange(n) * dt,
            "dist": np.arange(n) * v_kmh / 3.6 * dt,
            "v": np.full(n, v_kmh),
            "a": np.zeros(n),
            "throttle": np.full(n, 100.0),
            "brake": np.zeros(n, dtype=int),
            "p_elec_kw": p_kw,
            "p_lo_kw": p_kw,
            "p_hi_kw": p_kw,
            "state": classify_states(p_kw),
        }
    )
    df.attrs["dt"] = dt
    return df
