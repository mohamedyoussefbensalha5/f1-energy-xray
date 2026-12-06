"""FastF1 loading, caching and lap selection (EX-DAT-01..05).

Raw FastF1 data stays in the local cache directory, which is git-ignored (EX-DAT-07).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

TRACK_STATUS_NOT_GREEN = "24567"
"""FastF1 track status codes: 2 yellow, 4 SC, 5 red, 6 VSC, 7 VSC ending."""

TELEMETRY_COLUMNS = ["Time", "Distance", "Speed", "Throttle", "Brake", "nGear", "RPM"]


class SessionUnavailableError(RuntimeError):
    """Raised when a session (or its lap/telemetry data) cannot be loaded."""


def _fastf1() -> Any:
    import fastf1  # imported lazily: heavy, and not needed for synthetic runs

    return fastf1


def enable_cache(cache_dir: str | Path = "cache") -> Path:
    """Create and enable the FastF1 on-disk cache."""
    path = Path(cache_dir)
    path.mkdir(parents=True, exist_ok=True)
    _fastf1().Cache.enable_cache(str(path))
    return path


def load_session(year: int, gp: str | int, session: str, cache_dir: str | Path = "cache") -> Any:
    """Load a FastF1 session with laps, telemetry and track status.

    Parameters
    ----------
    year : int
        Season.
    gp : str or int
        Grand Prix name (fuzzy-matched by FastF1) or round number.
    session : str
        Session identifier, e.g. ``"Q"``, ``"R"``, ``"FP3"``.
    cache_dir : str or Path
        FastF1 cache directory.

    Returns
    -------
    fastf1.core.Session
        Loaded session.

    Raises
    ------
    SessionUnavailableError
        If the session does not exist or its timing/telemetry cannot be downloaded.
    """
    enable_cache(cache_dir)
    ff1 = _fastf1()
    try:
        ses = ff1.get_session(year, gp, session)
        ses.load(laps=True, telemetry=True, weather=False, messages=True)
        laps = ses.laps
    except Exception as exc:  # FastF1 raises many different error types
        hint = ""
        if type(exc).__name__ == "DataNotLoadedError":
            hint = " (timing/telemetry download failed: no network access or not yet published)"
        raise SessionUnavailableError(
            f"Could not load {year} {gp} {session}{hint}: {type(exc).__name__}"
        ) from exc
    if laps is None or len(laps) == 0:
        raise SessionUnavailableError(
            f"{year} {gp} {session}: no lap timing data available (network, access or not "
            "yet published)."
        )
    return ses


def load_session_with_fallback(
    year: int, gp: str | int, sessions: list[str], cache_dir: str | Path = "cache"
) -> tuple[Any, str]:
    """Try sessions in order and return the first that loads, with its identifier."""
    errors = []
    for s in sessions:
        try:
            return load_session(year, gp, s, cache_dir), s
        except SessionUnavailableError as exc:
            log.warning("%s", exc)
            errors.append(str(exc))
    raise SessionUnavailableError("No session could be loaded:\n  " + "\n  ".join(errors))


def valid_laps(laps: Any) -> Any:
    """Exclude deleted laps, in/out laps, laps without time and non-green track status.

    Implements EX-DAT-04.
    """
    out = laps.pick_wo_box()
    out = out[out["LapTime"].notna()]
    if "Deleted" in out.columns:
        out = out[out["Deleted"].fillna(False) == False]  # noqa: E712 (NA-safe)
    if "TrackStatus" in out.columns:
        out = out.pick_track_status(TRACK_STATUS_NOT_GREEN, how="none")
    return out


def rank_drivers(session: Any) -> list[str]:
    """Driver abbreviations ordered by their best valid lap time."""
    laps = valid_laps(session.laps)
    best = laps.groupby("Driver")["LapTime"].min().sort_values()
    return list(best.index)


def is_clean_air(session: Any, driver: str, lap: Any, gap_s: float = 1.0) -> bool:
    """Return True if no car was within ``gap_s`` seconds ahead during the lap (EX-DAT-05).

    The time gap is approximated as distance-to-car-ahead / own speed. Treat the
    result as a preference, not a hard filter.
    """
    try:
        car = lap.get_car_data().add_distance().add_driver_ahead()
    except Exception as exc:  # pragma: no cover - depends on FastF1 data
        log.warning("Clean-air check failed for %s: %s", driver, exc)
        return False
    v = car["Speed"].to_numpy(dtype=float) / 3.6
    gap_m = car["DistanceToDriverAhead"].to_numpy(dtype=float)
    ok = np.isfinite(gap_m) & (v > 10)
    if not ok.any():
        return True
    return bool(np.min(gap_m[ok] / v[ok]) > gap_s)


def _fastest_valid(session: Any, driver: str) -> Any:
    laps = valid_laps(session.laps.pick_drivers(driver))
    return laps.sort_values("LapTime").iloc[0] if len(laps) else None


def select_lap(
    session: Any,
    driver: str,
    lap: str | int = "fastest",
    prefer_clean_air: bool = True,
    tolerance: float = 0.005,
) -> tuple[Any, bool]:
    """Pick a lap of a driver among valid laps.

    Parameters
    ----------
    session : fastf1.core.Session
        Loaded session.
    driver : str
        Abbreviation, e.g. ``"VER"``.
    lap : {"fastest"} or int
        ``"fastest"`` or a lap number.
    prefer_clean_air : bool
        With ``"fastest"``, take the fastest clean-air lap if it is within
        ``tolerance`` (relative) of the overall fastest valid lap.
    tolerance : float
        Relative lap-time tolerance for the clean-air preference.

    Returns
    -------
    lap : fastf1.core.Lap
        Selected lap.
    clean_air : bool
        Clean-air flag of the selected lap.
    """
    laps = valid_laps(session.laps.pick_drivers(driver))
    if len(laps) == 0:
        raise SessionUnavailableError(f"No valid lap for {driver}.")
    if lap != "fastest":
        sel = laps[laps["LapNumber"] == int(lap)]
        if len(sel) == 0:
            raise SessionUnavailableError(f"Lap {lap} of {driver} is not a valid lap.")
        chosen = sel.iloc[0]
        return chosen, is_clean_air(session, driver, chosen)
    ordered = laps.sort_values("LapTime")
    fastest = ordered.iloc[0]
    clean = is_clean_air(session, driver, fastest)
    if clean or not prefer_clean_air:
        return fastest, clean
    limit = fastest["LapTime"] * (1 + tolerance)
    for _, cand in ordered.iloc[1:4].iterrows():
        if cand["LapTime"] > limit:
            break
        if is_clean_air(session, driver, cand):
            return cand, True
    return fastest, False


def get_lap_telemetry(session: Any, driver: str, lap: str | int = "fastest") -> pd.DataFrame:
    """Return car data with distance and X/Y position for one lap.

    Parameters
    ----------
    session : fastf1.core.Session
        Loaded session.
    driver : str
        Driver abbreviation.
    lap : {"fastest"} or int
        Lap selector, see :func:`select_lap`.

    Returns
    -------
    pandas.DataFrame
        Columns ``Time`` (timedelta from lap start), ``Distance`` [m], ``Speed``
        [km/h], ``Throttle`` [%], ``Brake`` (bool), ``nGear``, ``RPM``, ``X``, ``Y``
        [m]. ``attrs`` hold driver, lap number, lap time and clean-air flag.
    """
    the_lap, clean = select_lap(session, driver, lap)
    try:
        car = the_lap.get_car_data().add_distance()
        pos = the_lap.get_pos_data()
    except Exception as exc:
        raise SessionUnavailableError(f"No telemetry for {driver}: {exc}") from exc
    out = car[TELEMETRY_COLUMNS].copy().reset_index(drop=True)
    # Position is sampled on its own clock; interpolate it onto the car-data timestamps.
    if len(pos) >= 2:
        tc = car["SessionTime"].dt.total_seconds().to_numpy()
        tp = pos["SessionTime"].dt.total_seconds().to_numpy()
        for c in ("X", "Y"):
            out[c] = np.interp(tc, tp, pos[c].to_numpy(dtype=float)) / 10.0  # 1/10 m -> m
    fastest = _fastest_valid(session, driver)
    out.attrs.update(
        driver=driver,
        lap_number=int(the_lap["LapNumber"]),
        lap_time_s=float(the_lap["LapTime"].total_seconds()),
        fastest_lap_number=int(fastest["LapNumber"]) if fastest is not None else None,
        fastest_lap_time_s=(
            float(fastest["LapTime"].total_seconds()) if fastest is not None else None
        ),
        clean_air=clean,
        team=str(the_lap.get("Team", "")),
        synthetic=False,
        source="Telemetry: FastF1 (F1 live timing).",
    )
    return out
