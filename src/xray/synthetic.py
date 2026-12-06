"""Forward simulator producing synthetic laps with known MGU-K truth.

Used by the test-suite (TV-01..04) and by the CLI ``--synthetic`` mode when real
FastF1 data is unavailable. Synthetic results are always labelled as such.

The car is integrated with ``m dv/dt = (P_ICE + P_K) eta / v - drag - rolling``
at 100 Hz over a scripted profile, then sampled at ~3.7 Hz with timing jitter
and 1 km/h speed quantisation into a FastF1-like DataFrame.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from xray.config import VehicleConfig
from xray.constants import G_MS2, KMH_TO_MS

SIM_DT_S = 0.01
"""Forward integration step [s]."""

RAW_RATE_HZ = 3.7
"""Mean sample rate of the emulated FastF1 car data [Hz]."""


@dataclass(frozen=True)
class Phase:
    """One scripted segment of a synthetic lap.

    Attributes
    ----------
    name : str
        Label used to find the segment in the truth table.
    duration_s : float
        Length [s].
    kind : {"ft", "brake", "corner"}
        ``ft`` = full throttle with MGU-K power ``p_k_kw``; ``brake`` = brake
        pressed with extra deceleration ``brake_g``; ``corner`` = part throttle
        at constant speed.
    p_k_kw : float
        True MGU-K power during ``ft`` phases [kW].
    brake_g : float
        Brake deceleration (in g) on top of drag and rolling resistance.
    """

    name: str
    duration_s: float
    kind: str
    p_k_kw: float = 0.0
    brake_g: float = 0.0


def default_profile(
    deploy_kw: float = 350.0,
    deploy_s: float = 12.0,
    harvest_kw: float = 120.0,
    harvest_s: float = 3.0,
    ice_s: float = 6.0,
) -> list[Phase]:
    """TV-01 profile: corner, ICE lead-in, deploy, ICE only, super-clip harvest, braking."""
    return [
        Phase("corner_in", 2.0, "corner"),
        Phase("ice_lead", 2.0, "ft", 0.0),
        Phase("deploy", deploy_s, "ft", deploy_kw),
        Phase("ice_only", ice_s, "ft", 0.0),
        Phase("harvest", harvest_s, "ft", -harvest_kw),
        Phase("braking", 2.5, "brake", brake_g=3.5),
        Phase("corner_out", 2.0, "corner"),
    ]


@dataclass
class SyntheticLap:
    """Synthetic lap with its ground truth.

    Attributes
    ----------
    raw : pandas.DataFrame
        FastF1-like telemetry (``Time`` timedelta, ``Speed`` km/h, ``Throttle``,
        ``Brake`` bool, ``Distance``, ``nGear``, ``RPM``, ``X``, ``Y``).
    truth : pandas.DataFrame
        100 Hz truth: ``t``, ``v_ms``, ``dist``, ``p_k_kw`` (NaN off full throttle), ``phase``.
    phases : dict
        ``{name: (t_start, t_end)}`` [s].
    """

    raw: pd.DataFrame
    truth: pd.DataFrame
    phases: dict[str, tuple[float, float]] = field(default_factory=dict)

    def true_energy_mj(self, phase: str) -> float:
        """Return the true |P_K| energy of a phase [MJ]."""
        tr = self.truth[self.truth["phase"] == phase]
        return float(np.nansum(np.abs(tr["p_k_kw"])) * SIM_DT_S / 1000.0)


def simulate_lap(
    cfg: VehicleConfig,
    profile: list[Phase] | None = None,
    v0_kmh: float = 150.0,
    seed: int = 0,
    raw_rate_hz: float = RAW_RATE_HZ,
    jitter: float = 0.25,
    quantise_speed: bool = True,
    driver: str = "SYN",
) -> SyntheticLap:
    """Integrate a scripted lap forward and sample it like FastF1 car data.

    Parameters
    ----------
    cfg : VehicleConfig
        Vehicle used by the simulator (nominal values = "true" car).
    profile : list of Phase, optional
        Segments; defaults to :func:`default_profile`.
    v0_kmh : float
        Initial speed [km/h].
    seed : int
        Seed for the sampling jitter.
    raw_rate_hz : float
        Mean telemetry sample rate [Hz].
    jitter : float
        Relative jitter of the sample interval (uniform +/-).
    quantise_speed : bool
        Round speed to integer km/h, as FastF1 does.
    driver : str
        Label stored in ``raw.attrs["driver"]``.

    Returns
    -------
    SyntheticLap
    """
    profile = profile or default_profile()
    n_steps = [int(round(p.duration_s / SIM_DT_S)) for p in profile]
    n = sum(n_steps)
    t = np.arange(n + 1) * SIM_DT_S
    v = np.empty(n + 1)
    v[0] = v0_kmh * KMH_TO_MS
    p_k = np.full(n + 1, np.nan)
    throttle = np.zeros(n + 1)
    brake = np.zeros(n + 1, dtype=bool)
    heading_rate = np.zeros(n + 1)
    phase = np.empty(n + 1, dtype=object)
    phases: dict[str, tuple[float, float]] = {}

    m, k_drag = cfg.mass_kg, 0.5 * cfg.rho * cfg.cda_m2
    i = 0
    for ph, ns in zip(profile, n_steps, strict=True):
        phases[ph.name] = (i * SIM_DT_S, (i + ns) * SIM_DT_S)
        for _ in range(ns):
            resist = k_drag * v[i] ** 2 + cfg.crr * m * G_MS2
            if ph.kind == "ft":
                force = (cfg.p_ice_kw + ph.p_k_kw) * 1000.0 * cfg.eta_drive / v[i] - resist
                p_k[i], throttle[i] = ph.p_k_kw, 100.0
            elif ph.kind == "brake":
                force = -resist - ph.brake_g * G_MS2 * m
                brake[i] = True
            elif ph.kind == "corner":
                force = 0.0
                throttle[i] = 40.0
                heading_rate[i] = v[i] / 120.0  # 120 m radius
            else:
                raise ValueError(f"Unknown phase kind {ph.kind!r}")
            phase[i] = ph.name
            v[i + 1] = max(v[i] + force / m * SIM_DT_S, 5.0)
            i += 1
    for arr in (phase, p_k, throttle, brake):
        arr[n] = arr[n - 1]
    dist = np.concatenate([[0.0], np.cumsum(0.5 * (v[1:] + v[:-1]) * SIM_DT_S)])
    heading = np.cumsum(heading_rate) * SIM_DT_S
    x = np.cumsum(v * np.cos(heading)) * SIM_DT_S
    y = np.cumsum(v * np.sin(heading)) * SIM_DT_S
    truth = pd.DataFrame(dict(t=t, v_ms=v, dist=dist, p_k_kw=p_k, phase=phase))

    rng = np.random.default_rng(seed)
    step = 1.0 / raw_rate_hz
    ts = np.cumsum(step * (1.0 + rng.uniform(-jitter, jitter, int(t[-1] / step * 1.5) + 10)))
    ts = np.concatenate([[0.0], ts[ts < t[-1]]])
    idx = np.clip(np.searchsorted(t, ts, side="right") - 1, 0, n)  # state held at sample time
    speed = np.interp(ts, t, v) * 3.6
    if quantise_speed:
        speed = np.round(speed)
    raw = pd.DataFrame(
        {
            "Time": pd.to_timedelta(ts, unit="s"),
            "Distance": np.interp(ts, t, dist),
            "Speed": speed,
            "Throttle": throttle[idx],
            "Brake": brake[idx],
            "nGear": np.clip((speed // 45).astype(int) + 1, 1, 8),
            "RPM": 10500 + (speed % 45) * 40,
            "X": np.interp(ts, t, x),
            "Y": np.interp(ts, t, y),
        }
    )
    # FastF1 occasionally repeats a timestamp; emulate it so de-duplication is exercised.
    raw = pd.concat([raw.iloc[:11], raw.iloc[10:11], raw.iloc[11:]], ignore_index=True)
    raw.attrs.update(driver=driver, synthetic=True, lap_time_s=float(t[-1]))
    return SyntheticLap(raw=raw, truth=truth, phases=phases)


SYNTHETIC_DRIVERS: dict[str, dict[str, float]] = {
    "SYA": dict(deploy_kw=350.0, deploy_s=12.0, harvest_kw=120.0, harvest_s=3.0),
    "SYB": dict(deploy_kw=350.0, deploy_s=10.0, harvest_kw=150.0, harvest_s=3.0),
    "SYC": dict(deploy_kw=300.0, deploy_s=14.0, harvest_kw=100.0, harvest_s=2.0),
    "SYD": dict(deploy_kw=350.0, deploy_s=11.0, harvest_kw=200.0, harvest_s=2.0),
}
"""Fictitious drivers with different scripted strategies (for demos/plots only)."""
