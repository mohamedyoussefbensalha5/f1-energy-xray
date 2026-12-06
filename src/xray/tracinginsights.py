"""Backup data source: TracingInsights public telemetry archives (EX-DAT-01..05).

TracingInsights (https://github.com/TracingInsights) publishes one Git repository per
season with per-lap telemetry generated from the official F1 live-timing data with
FastF1 (dataset licence: Apache-2.0). The project's study of existing work lists it as the backup
source when FastF1 cannot download a session directly (for example when the live-timing
server requires an F1 account).

Files are fetched with a partial, sparse Git clone into ``data/raw/`` (git-ignored,
EX-DAT-07): only the JSON files of the requested session are downloaded.

Credit: telemetry data by TracingInsights, generated with FastF1. Independent project,
not affiliated with Formula 1, the FIA or any team.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from xray.data import TRACK_STATUS_NOT_GREEN, SessionUnavailableError

REPO_URL = "https://github.com/TracingInsights/{year}"
"""Repository URL template (one repository per season)."""

DEFAULT_ROOT = Path("data/raw/tracinginsights")
"""Local clone root; ``data/raw/`` is git-ignored."""

SESSION_FOLDERS = {
    "Q": "Qualifying",
    "R": "Race",
    "S": "Sprint",
    "SQ": "Sprint Qualifying",
    "FP1": "Practice 1",
    "FP2": "Practice 2",
    "FP3": "Practice 3",
}
"""FastF1 session identifiers -> TracingInsights folder names."""

XY_SCALE_M = 0.1
"""X/Y are stored in FastF1 units (1/10 m)."""

CITATION = "Telemetry: TracingInsights (github.com/TracingInsights), generated with FastF1."


@dataclass
class TISession:
    """A TracingInsights session on disk.

    Attributes
    ----------
    year : int
        Season.
    event : str
        Event folder name, e.g. ``"Italian Grand Prix"``.
    session : str
        Session folder name, e.g. ``"Qualifying"``.
    path : Path
        Session directory.
    laps : pandas.DataFrame
        One row per lap: ``Driver``, ``Team``, ``LapNumber``, ``LapTime`` [s],
        ``PitInTime``, ``PitOutTime``, ``Deleted``, ``TrackStatus``, ``FastF1Generated``,
        ``Segment`` (Q1/Q2/Q3 when available).
    """

    year: int
    event: str
    session: str
    path: Path
    laps: pd.DataFrame

    @property
    def label(self) -> str:
        """Short human-readable label."""
        return f"{self.year} {self.event} {self.session}"


def session_folder(session: str) -> str:
    """Map a FastF1 session identifier (``"Q"``) to the archive folder name."""
    return SESSION_FOLDERS.get(session.upper(), session)


def resolve_event_name(year: int, gp: str | int) -> str:
    """Return the official event name (folder name) for a GP name, location or round.

    Uses the FastF1 event schedule (no F1 account needed). If the schedule cannot be
    loaded, ``gp`` is returned unchanged so an exact folder name still works.
    """
    try:
        import fastf1

        return str(fastf1.get_event(year, gp)["EventName"])
    except Exception:  # schedule unavailable: assume gp is already the folder name
        return str(gp)


def fetch_session(
    year: int, event: str, session: str, root: str | Path = DEFAULT_ROOT, timeout_s: float = 900.0
) -> Path:
    """Download one session's JSON files with a partial sparse clone (needs ``git``).

    Parameters
    ----------
    year : int
        Season (selects the repository).
    event : str
        Event folder name, e.g. ``"Italian Grand Prix"``.
    session : str
        Session folder name, e.g. ``"Qualifying"``.
    root : str or Path
        Clone root; the repository goes to ``root/<year>``.
    timeout_s : float
        Timeout per git command [s].

    Returns
    -------
    Path
        The session directory.

    Raises
    ------
    SessionUnavailableError
        If git is missing, the clone fails or the session folder does not exist.
    """
    repo = Path(root) / str(year)
    target = repo / event / session
    if (target / "drivers.json").is_file():
        return target
    if shutil.which("git") is None:
        raise SessionUnavailableError("git is required to fetch TracingInsights data.")

    def run(*args: str) -> None:
        res = subprocess.run(
            ["git", *args],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            env={**os.environ, "GIT_LFS_SKIP_SMUDGE": "1"},
        )
        if res.returncode != 0:
            raise SessionUnavailableError(
                f"git {' '.join(args[:2])} failed: {res.stderr.strip()[-400:]}"
            )

    if not (repo / ".git").is_dir():
        repo.parent.mkdir(parents=True, exist_ok=True)
        run(
            "clone",
            "--depth",
            "1",
            "--filter=blob:none",
            "--no-checkout",
            REPO_URL.format(year=year),
            str(repo),
        )
    run(
        "-C",
        str(repo),
        "checkout",
        "HEAD",
        "--",
        f":(glob){event}/{session}/*.json",
        f":(glob){event}/{session}/*/*.json",
        "LICENSE",
    )
    if not (target / "drivers.json").is_file():
        raise SessionUnavailableError(f"No TracingInsights data for {year} {event} {session}.")
    return target


def _num(values: list[Any]) -> np.ndarray:
    """Convert a JSON list with ``"None"`` / null entries to float with NaN."""
    return pd.to_numeric(pd.Series(values).replace({"None": np.nan}), errors="coerce").to_numpy()


def _flag(values: list[Any]) -> np.ndarray:
    return np.array([v is True or v == "True" for v in values], dtype=bool)


def load_ti_session(
    year: int, event: str, session: str, root: str | Path = DEFAULT_ROOT, fetch: bool = True
) -> TISession:
    """Load (and optionally fetch) a TracingInsights session's lap table.

    Parameters
    ----------
    year : int
        Season.
    event : str
        Event folder name (see :func:`resolve_event_name`).
    session : str
        Session folder name or FastF1 identifier (``"Q"``).
    root : str or Path
        Clone root.
    fetch : bool
        Download missing files with :func:`fetch_session`.

    Returns
    -------
    TISession

    Raises
    ------
    SessionUnavailableError
        If the session cannot be found or fetched.
    """
    folder = session_folder(session)
    path = Path(root) / str(year) / event / folder
    if fetch:
        path = fetch_session(year, event, folder, root)
    if not path.is_dir():
        raise SessionUnavailableError(f"{path} does not exist.")
    frames = []
    for lt in sorted(path.glob("*/laptimes.json")):
        d = json.loads(lt.read_text(encoding="utf-8"))
        n = len(d.get("lap", []))
        if n == 0:
            continue
        frames.append(
            pd.DataFrame(
                {
                    "Driver": lt.parent.name,
                    "Team": d.get("team", [""] * n),
                    "LapNumber": _num(d["lap"]).astype(int),
                    "LapTime": _num(d["time"]),
                    "PitInTime": _num(d.get("pin", ["None"] * n)),
                    "PitOutTime": _num(d.get("pout", ["None"] * n)),
                    "Deleted": _flag(d.get("del", [False] * n)),
                    "TrackStatus": [str(s) for s in d.get("status", ["1"] * n)],
                    "FastF1Generated": _flag(d.get("ff1G", [False] * n)),
                    "Segment": d.get("qs", [""] * n),
                }
            )
        )
    if not frames:
        raise SessionUnavailableError(f"No lap data in {path}.")
    return TISession(
        year=year, event=event, session=folder, path=path, laps=pd.concat(frames, ignore_index=True)
    )


def valid_laps(laps: pd.DataFrame) -> pd.DataFrame:
    """Keep valid laps, with the same rules as :func:`xray.data.valid_laps` (EX-DAT-04).

    Excludes laps without a time, in/out laps, deleted laps, FastF1-generated laps and
    laps with yellow / SC / red / VSC track status.
    """
    bad_status = laps["TrackStatus"].apply(lambda s: any(c in s for c in TRACK_STATUS_NOT_GREEN))
    keep = (
        laps["LapTime"].notna()
        & laps["PitInTime"].isna()
        & laps["PitOutTime"].isna()
        & ~laps["Deleted"]
        & ~laps["FastF1Generated"]
        & ~bad_status
    )
    return laps[keep]


def rank_drivers(ses: TISession) -> list[str]:
    """Driver abbreviations ordered by best valid lap time."""
    best = valid_laps(ses.laps).groupby("Driver")["LapTime"].min().sort_values()
    return list(best.index)


def _read_tel(ses: TISession, driver: str, lap: int) -> pd.DataFrame:
    f = ses.path / driver / f"{lap}_tel.json"
    if not f.is_file():
        raise SessionUnavailableError(f"No telemetry file for {driver} lap {lap}.")
    tel = json.loads(f.read_text(encoding="utf-8"))["tel"]
    return pd.DataFrame(
        {
            k: tel[k]
            for k in (
                "time",
                "distance",
                "speed",
                "throttle",
                "brake",
                "gear",
                "rpm",
                "x",
                "y",
                "DistanceToDriverAhead",
            )
            if k in tel
        }
    )


def is_clean_air(tel: pd.DataFrame, gap_s: float = 1.0) -> bool:
    """Return True if no car was within ``gap_s`` s ahead during the lap (EX-DAT-05).

    Uses ``DistanceToDriverAhead`` / own speed as the time gap. A preference, not a filter.
    """
    if "DistanceToDriverAhead" not in tel.columns:
        return True
    gap_m = _num(list(tel["DistanceToDriverAhead"]))
    v = tel["speed"].to_numpy(dtype=float) / 3.6
    ok = np.isfinite(gap_m) & (v > 10)
    return bool(not ok.any() or np.min(gap_m[ok] / v[ok]) > gap_s)


def get_lap_telemetry(
    ses: TISession,
    driver: str,
    lap: str | int = "fastest",
    prefer_clean_air: bool = True,
    tolerance: float = 0.005,
) -> pd.DataFrame:
    """Return one lap as FastF1-like car data (same format as :func:`xray.data.get_lap_telemetry`).

    Parameters
    ----------
    ses : TISession
        Loaded session.
    driver : str
        Driver abbreviation.
    lap : {"fastest"} or int
        Lap selector.
    prefer_clean_air : bool
        With ``"fastest"``, take the fastest clean-air lap if within ``tolerance``.
    tolerance : float
        Relative lap-time tolerance for the clean-air preference.

    Returns
    -------
    pandas.DataFrame
        ``Time`` (timedelta), ``Distance`` [m], ``Speed`` [km/h], ``Throttle`` [%],
        ``Brake`` (bool), ``nGear``, ``RPM``, ``X``, ``Y`` [m]; ``attrs`` as in ``xray.data``.

    Notes
    -----
    The archive stores FastF1's merged car + position telemetry: position samples carry
    linearly interpolated speed, so the series is ~7 Hz although car data is ~3.7 Hz.
    The pipeline interpolates linearly anyway, so this adds no information and no bias.
    """
    laps = valid_laps(ses.laps[ses.laps["Driver"] == driver]).sort_values("LapTime")
    if laps.empty:
        raise SessionUnavailableError(f"No valid lap for {driver}.")
    if lap != "fastest":
        laps = laps[laps["LapNumber"] == int(lap)]
        if laps.empty:
            raise SessionUnavailableError(f"Lap {lap} of {driver} is not a valid lap.")
    chosen = laps.iloc[0]
    fastest = chosen
    tel = _read_tel(ses, driver, int(chosen["LapNumber"]))
    clean = is_clean_air(tel)
    if lap == "fastest" and prefer_clean_air and not clean:
        limit = chosen["LapTime"] * (1 + tolerance)
        for _, cand in laps.iloc[1:4].iterrows():
            if cand["LapTime"] > limit:
                break
            try:
                cand_tel = _read_tel(ses, driver, int(cand["LapNumber"]))
            except SessionUnavailableError:
                continue
            if is_clean_air(cand_tel):
                chosen, tel, clean = cand, cand_tel, True
                break
    out = pd.DataFrame(
        {
            "Time": pd.to_timedelta(tel["time"].to_numpy(dtype=float), unit="s"),
            "Distance": tel["distance"].to_numpy(dtype=float),
            "Speed": tel["speed"].to_numpy(dtype=float),
            "Throttle": tel["throttle"].to_numpy(dtype=float),
            "Brake": tel["brake"].to_numpy(dtype=float) > 0.5,
            "nGear": tel["gear"].to_numpy() if "gear" in tel else 0,
            "RPM": tel["rpm"].to_numpy(dtype=float) if "rpm" in tel else np.nan,
            "X": tel["x"].to_numpy(dtype=float) * XY_SCALE_M,
            "Y": tel["y"].to_numpy(dtype=float) * XY_SCALE_M,
        }
    )
    out.attrs.update(
        driver=driver,
        lap_number=int(chosen["LapNumber"]),
        lap_time_s=float(chosen["LapTime"]),
        fastest_lap_number=int(fastest["LapNumber"]),
        fastest_lap_time_s=float(fastest["LapTime"]),
        clean_air=clean,
        team=str(chosen["Team"]),
        synthetic=False,
        source=CITATION,
    )
    return out
