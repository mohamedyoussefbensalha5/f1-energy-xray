"""Reusable end-to-end pipeline shared by the CLI and the web API.

``load_laps`` picks the data source and the laps, ``analyse_laps`` runs the physics,
uncertainty and checks on each lap. Neither function plots or writes files.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from xray.checks import check_regulation, data_quality_notes
from xray.config import VehicleConfig
from xray.constants import EraLimits
from xray.physics import LapKPIs, battery_cut_points, compute_energy_xray, energy_summary

Log = Callable[[str], None]

SOURCES = ("auto", "fastf1", "tracinginsights")
"""Accepted values for the ``source`` argument of :func:`load_laps`."""


def _quiet(_: str) -> None:
    """Discard log messages."""


@dataclass
class LoadedLaps:
    """Laps ready for analysis.

    Attributes
    ----------
    laps : dict of pandas.DataFrame
        Raw FastF1-like telemetry per driver, in ranking order.
    source : str
        Human-readable data source actually used.
    context : str
        Short session label, e.g. ``"2026 Italian Grand Prix Qualifying"``.
    synthetic : bool
        True for simulated laps.
    skipped : dict of str
        Drivers that could not be loaded, with the reason.
    """

    laps: dict[str, pd.DataFrame]
    source: str
    context: str
    synthetic: bool = False
    skipped: dict[str, str] = field(default_factory=dict)


@dataclass
class LapAnalysis:
    """Result of analysing one lap.

    Attributes
    ----------
    driver : str
        Driver abbreviation.
    df : pandas.DataFrame
        Output of :func:`xray.physics.compute_energy_xray`.
    kpis : LapKPIs
        Energy KPIs.
    warnings, notes : list of str
        Regulation warnings and data-quality notes.
    cut_points_m : list of float
        Battery cut points [m].
    elapsed_s : float
        Computation time [s].
    """

    driver: str
    df: pd.DataFrame
    kpis: LapKPIs
    warnings: list[str]
    notes: list[str]
    cut_points_m: list[float]
    elapsed_s: float


def pick_drivers(spec: str, ranked: list[str]) -> list[str]:
    """Resolve ``"topN"`` or a comma-separated list of abbreviations."""
    m = re.fullmatch(r"top(\d+)", spec.strip().lower())
    if m:
        return ranked[: int(m.group(1))]
    return [d.strip().upper() for d in spec.split(",") if d.strip()]


def _load_fastf1(
    year: int,
    gp: str,
    session: str,
    drivers: str,
    lap: str | int,
    sessions: list[str],
    cache_dir: str,
    log: Log,
) -> LoadedLaps:
    from xray.data import get_lap_telemetry, load_session_with_fallback, rank_drivers

    ses, used = load_session_with_fallback(year, gp, sessions, cache_dir)
    if used != session:
        log(f"Session {session} unavailable; using fallback session {used}.")
    out = LoadedLaps({}, f"{year} {gp} {used} (FastF1)", f"{year} {gp} {used}")
    for d in pick_drivers(drivers, rank_drivers(ses)):
        try:
            out.laps[d] = get_lap_telemetry(ses, d, lap)
        except Exception as exc:  # keep going with the other drivers
            out.skipped[d] = str(exc)
    return out


def _load_ti(
    year: int, gp: str, session: str, drivers: str, lap: str | int, ti_root: str, log: Log
) -> LoadedLaps:
    from xray import tracinginsights as ti

    event = ti.resolve_event_name(year, gp)
    log(f"Fetching {year} {event} {session} from the TracingInsights archive.")
    ses = ti.load_ti_session(year, event, session, root=ti_root)
    out = LoadedLaps({}, f"{ses.label} (TracingInsights archive)", ses.label)
    for d in pick_drivers(drivers, ti.rank_drivers(ses)):
        try:
            out.laps[d] = ti.get_lap_telemetry(ses, d, lap)
        except Exception as exc:
            out.skipped[d] = str(exc)
    return out


def load_laps(
    year: int,
    gp: str,
    session: str,
    drivers: str = "top4",
    *,
    source: str = "auto",
    lap: str | int = "fastest",
    fallback_sessions: tuple[str, ...] = ("FP3", "FP2", "FP1"),
    cache_dir: str = "cache",
    ti_root: str = "data/raw/tracinginsights",
    log: Log = _quiet,
) -> LoadedLaps:
    """Load the laps to analyse from FastF1 and/or the TracingInsights archive.

    Parameters
    ----------
    year, gp, session : int, str, str
        Session selector (``gp`` may be a name, location or round).
    drivers : str
        ``"topN"`` or comma-separated abbreviations.
    source : {"auto", "fastf1", "tracinginsights"}
        ``auto`` tries FastF1 (requested session only), then the archive.
    lap : {"fastest"} or int
        Lap selector.
    fallback_sessions : tuple of str
        Sessions tried after ``session`` when ``source == "fastf1"``.
    cache_dir, ti_root : str
        FastF1 cache and archive clone directories (both git-ignored).
    log : callable
        Receives progress messages.

    Returns
    -------
    LoadedLaps

    Raises
    ------
    SessionUnavailableError
        If no source could provide the session.
    ValueError
        On an unknown source.
    """
    from xray.data import SessionUnavailableError

    if source not in SOURCES:
        raise ValueError(f"Unknown source {source!r}; expected one of {SOURCES}.")
    lap = lap if lap == "fastest" else int(lap)
    if source == "tracinginsights":
        return _load_ti(year, gp, session, drivers, lap, ti_root, log)
    sessions = [session]
    if source == "fastf1":
        sessions += [s for s in fallback_sessions if s != session]
        return _load_fastf1(year, gp, session, drivers, lap, sessions, cache_dir, log)
    try:
        log("Trying FastF1.")
        return _load_fastf1(year, gp, session, drivers, lap, sessions, cache_dir, log)
    except SessionUnavailableError as exc:
        log(
            f"FastF1 download failed ({str(exc).splitlines()[0]}); "
            "trying the TracingInsights archive."
        )
        return _load_ti(year, gp, session, drivers, lap, ti_root, log)


def load_synthetic_laps(cfg: VehicleConfig, drivers: str = "top4") -> LoadedLaps:
    """Build simulated laps of the fictitious drivers in ``SYNTHETIC_DRIVERS``."""
    from xray.synthetic import SYNTHETIC_DRIVERS, default_profile, simulate_lap

    names = pick_drivers(drivers, list(SYNTHETIC_DRIVERS))
    names = [n for n in names if n in SYNTHETIC_DRIVERS] or list(SYNTHETIC_DRIVERS)
    laps = {
        n: simulate_lap(cfg, default_profile(**SYNTHETIC_DRIVERS[n]), seed=i, driver=n).raw
        for i, n in enumerate(names)
    }
    return LoadedLaps(
        laps, "Synthetic laps (forward simulation)", "Synthetic demo lap", synthetic=True
    )


def analyse_laps(
    loaded: LoadedLaps,
    cfg: VehicleConfig,
    limits: EraLimits,
    *,
    adaptive: bool = False,
    monte_carlo: bool = True,
    log: Log = _quiet,
) -> dict[str, LapAnalysis]:
    """Run the Energy X-Ray on every loaded lap.

    Parameters
    ----------
    loaded : LoadedLaps
        Output of :func:`load_laps` or :func:`load_synthetic_laps`.
    cfg : VehicleConfig
        Vehicle assumptions (possibly with overrides).
    limits : EraLimits
        Regulation limits of the season.
    adaptive, monte_carlo : bool
        Passed to :func:`xray.physics.compute_energy_xray`.
    log : callable
        Receives one message per analysed lap.

    Returns
    -------
    dict of LapAnalysis
        Keyed by driver, in the order of ``loaded.laps``.
    """
    out: dict[str, LapAnalysis] = {}
    for drv, raw in loaded.laps.items():
        t0 = time.perf_counter()
        df = compute_energy_xray(raw, cfg, limits, adaptive=adaptive, monte_carlo=monte_carlo)
        out[drv] = LapAnalysis(
            driver=drv,
            df=df,
            kpis=energy_summary(df),
            warnings=check_regulation(df, limits),
            notes=data_quality_notes(df),
            cut_points_m=[float(c) for c in battery_cut_points(df)],
            elapsed_s=time.perf_counter() - t0,
        )
        log(f"{drv}: {describe_lap(df.attrs)}")
    return out


def describe_lap(attrs: dict) -> str:
    """One-line description of which lap was analysed and why."""
    if attrs.get("synthetic"):
        return "synthetic lap"
    text = f"lap {attrs.get('lap_number')} ({attrs.get('lap_time_s', float('nan')):.3f} s"
    text += ", clean air)" if attrs.get("clean_air") else ", car within 1 s ahead)"
    fl = attrs.get("fastest_lap_number")
    if fl is not None and fl != attrs.get("lap_number"):
        text += (
            f", chosen for clean air instead of fastest lap {fl} "
            f"({attrs.get('fastest_lap_time_s', float('nan')):.3f} s)"
        )
    return text


def headline_driver(analyses: dict[str, LapKPIs]) -> str:
    """First-ranked driver whose lap has enough valid telemetry (else the first one)."""
    from xray.constants import MIN_VALID_DATA_PCT

    for drv, k in analyses.items():
        if k.valid_data_pct >= MIN_VALID_DATA_PCT:
            return drv
    return next(iter(analyses))


def headline(kpi: LapKPIs, driver: str, context: str, synthetic: bool) -> str:
    """Draft a social-media headline that states the estimate with its range."""
    rng = (
        f" (80 % range {kpi.deployed_p10_mj:.1f}-{kpi.deployed_p90_mj:.1f} MJ)"
        if np.isfinite(kpi.deployed_p10_mj)
        else ""
    )
    source = "simulated telemetry" if synthetic else "public telemetry"
    text = (
        f"{context}: from {source} and physics, I estimate {driver}'s lap used "
        f"about {kpi.deployed_mj:.1f} MJ of MGU-K deployment{rng}, with "
        f"{kpi.pct_deploy:.0f} % of the lap on electric boost. Independent estimate, "
        "not team data."
    )
    return ("[SYNTHETIC DEMO, not real data] " + text) if synthetic else text
