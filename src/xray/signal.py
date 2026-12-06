"""Resampling and Savitzky-Golay filtering of lap telemetry (EX-SIG-01..05)."""

from __future__ import annotations

from typing import Literal

import numpy as np
import pandas as pd
from scipy.signal import freqz, savgol_coeffs, savgol_filter

from xray.constants import (
    A_IMPOSSIBLE_MS2,
    A_PLAUSIBLE_MAX_MS2,
    FROZEN_MIN_S,
    KMH_TO_MS,
    RESAMPLE_DT_S,
    SG_ADAPTIVE_MARGIN_S,
    SG_ADAPTIVE_WINDOW_S,
    SG_POLYORDER,
    SG_WINDOW_S,
    THROTTLE_VALID_MAX_PCT,
)

_CONTINUOUS = {
    "Distance": "dist",
    "Speed": "v_kmh",
    "Throttle": "throttle",
    "RPM": "rpm",
    "X": "x",
    "Y": "y",
}
_DISCRETE = {"Brake": "brake", "nGear": "ngear"}


def time_seconds(time: pd.Series | np.ndarray) -> np.ndarray:
    """Convert a FastF1 ``Time`` column (timedelta) or numeric seconds to float seconds."""
    s = pd.Series(time)
    if pd.api.types.is_timedelta64_dtype(s):
        return s.dt.total_seconds().to_numpy(dtype=float)
    return s.to_numpy(dtype=float)


def raw_nyquist_hz(time: pd.Series | np.ndarray) -> float:
    """Nyquist frequency [Hz] of irregularly sampled raw data (from the median step)."""
    t = np.unique(time_seconds(time))
    return 0.5 / float(np.median(np.diff(t)))


def _clean_raw(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.copy()
    df["_t"] = time_seconds(df["Time"])
    df = df.dropna(subset=["_t", "Speed"]).sort_values("_t", kind="stable")
    return df.drop_duplicates(subset="_t", keep="first")


def _same_value_run(v: np.ndarray, i: int) -> tuple[int, int]:
    """Bounds (inclusive) of the run of values identical to ``v[i]`` around index ``i``."""
    lo, hi = i, i
    while lo > 0 and v[lo - 1] == v[i]:
        lo -= 1
    while hi + 1 < v.size and v[hi + 1] == v[i]:
        hi += 1
    return lo, hi


def _implausible_sorted(
    t: np.ndarray, v_kmh: np.ndarray, a_max: float, throttle: np.ndarray | None = None
) -> np.ndarray:
    v = v_kmh * KMH_TO_MS
    rate = np.abs(np.diff(v)) / np.diff(t)
    mask = np.zeros(t.size, dtype=bool)
    # Rule 1: a jump that ends a frozen run, or an impossible jump on its own.
    for j in np.flatnonzero(rate > a_max):
        k = j
        while k > 0 and v_kmh[k - 1] == v_kmh[j]:  # run of identical values feeding the jump
            k -= 1
        if t[j] - t[k] >= FROZEN_MIN_S or rate[j] > A_IMPOSSIBLE_MS2:
            mask[k : j + 2] = True
    # Rule 2: an out-of-range throttle reading marks a frozen channel, even without a jump
    # (e.g. frozen until the end of the lap); the whole constant-speed run is excluded.
    if throttle is not None:
        for i in np.flatnonzero(throttle > THROTTLE_VALID_MAX_PCT):
            if mask[i]:
                continue
            lo, hi = _same_value_run(v_kmh, i)
            if t[hi] - t[lo] >= FROZEN_MIN_S:
                mask[lo : hi + 1] = True
            else:
                mask[i] = True
    return mask


def implausible_mask(raw: pd.DataFrame, a_max: float = A_PLAUSIBLE_MAX_MS2) -> np.ndarray:
    """Flag raw samples that are physically implausible telemetry artifacts.

    In FastF1 data a channel sometimes *freezes* (speed, throttle and brake stuck for a few
    seconds) and then jumps to the true value. A jump faster than ``a_max`` (about 6 g)
    that ends a run of identical speed values lasting at least ``FROZEN_MIN_S`` is
    flagged, together with that run. A jump faster than ``A_IMPOSSIBLE_MS2`` (about 10 g)
    is flagged on its own. Single jittery sample pairs in heavy braking are not flagged.

    Parameters
    ----------
    raw : pandas.DataFrame
        FastF1-like telemetry with ``Time`` and ``Speed`` [km/h].
    a_max : float
        Plausibility limit [m/s^2].

    Returns
    -------
    numpy.ndarray
        Boolean mask aligned with the rows of ``raw``.
    """
    df = _clean_raw(raw)
    thr = df["Throttle"].to_numpy(dtype=float) if "Throttle" in df.columns else None
    flags = _implausible_sorted(
        df["_t"].to_numpy(dtype=float), df["Speed"].to_numpy(dtype=float), a_max, thr
    )
    by_time = pd.Series(flags, index=df["_t"].to_numpy())
    t_all = pd.Series(time_seconds(raw["Time"]))
    return t_all.map(by_time).fillna(False).to_numpy(dtype=bool)


def _hold_indices(t_raw: np.ndarray, grid: np.ndarray, method: str) -> np.ndarray:
    if method == "zoh":
        return np.clip(np.searchsorted(t_raw, grid, side="right") - 1, 0, len(t_raw) - 1)
    # nearest neighbour
    right = np.clip(np.searchsorted(t_raw, grid, side="left"), 1, len(t_raw) - 1)
    left = right - 1
    choose_left = (grid - t_raw[left]) <= (t_raw[right] - grid)
    return np.where(choose_left, left, right)


def resample_lap(
    raw: pd.DataFrame,
    dt: float = RESAMPLE_DT_S,
    discrete_method: Literal["nearest", "zoh"] = "nearest",
) -> pd.DataFrame:
    """Resample FastF1-like telemetry onto a uniform time grid.

    Continuous signals (speed, distance, throttle, RPM, X, Y) are linearly
    interpolated. Binary/discrete signals (brake, gear) are resampled with
    nearest-neighbour or zero-order hold, never linearly (EX-SIG-05).

    Parameters
    ----------
    raw : pandas.DataFrame
        Must contain ``Time`` (timedelta or seconds), ``Distance`` [m],
        ``Speed`` [km/h], ``Throttle`` [%] and ``Brake`` (bool or 0/1).
        ``nGear``, ``RPM``, ``X``, ``Y`` are carried over if present.
    dt : float
        Grid step [s].
    discrete_method : {"nearest", "zoh"}
        Resampling method for brake and gear.

    Returns
    -------
    pandas.DataFrame
        Columns ``t`` [s], ``dist`` [m], ``v_kmh``, ``throttle`` [%],
        ``brake`` (int 0/1) and the optional ones (``ngear``, ``rpm``, ``x``, ``y``).
    """
    required = {"Time", "Distance", "Speed", "Throttle", "Brake"}
    missing = required - set(raw.columns)
    if missing:
        raise KeyError(f"Telemetry is missing columns: {sorted(missing)}")
    if discrete_method not in ("nearest", "zoh"):
        raise ValueError("discrete_method must be 'nearest' or 'zoh'.")

    df = _clean_raw(raw)
    if len(df) < 4:
        raise ValueError("Need at least 4 distinct samples to resample a lap.")
    t_raw = df["_t"].to_numpy(dtype=float)

    n = int(np.floor((t_raw[-1] - t_raw[0]) / dt + 1e-9)) + 1
    grid = t_raw[0] + dt * np.arange(n)
    out: dict[str, np.ndarray] = {"t": grid}
    for src, dst in _CONTINUOUS.items():
        if src in df.columns:
            y = df[src].to_numpy(dtype=float)
            ok = np.isfinite(y)
            out[dst] = np.interp(grid, t_raw[ok], y[ok])
    idx = _hold_indices(t_raw, grid, discrete_method)
    brake = df["Brake"].fillna(False).to_numpy()
    out["brake"] = (brake.astype(float) > 0.5).astype(np.int8)[idx]
    if "nGear" in df.columns:
        out["ngear"] = df["nGear"].to_numpy()[idx]
    bad = _implausible_sorted(
        t_raw,
        df["Speed"].to_numpy(dtype=float),
        A_PLAUSIBLE_MAX_MS2,
        df["Throttle"].to_numpy(dtype=float),
    )
    out["implausible"] = np.interp(grid, t_raw, bad.astype(float)) > 0.0
    res = pd.DataFrame(out)
    res = res[
        ["t", "dist", "v_kmh", "throttle", "brake"]
        + [c for c in ("ngear", "rpm", "x", "y", "implausible") if c in res.columns]
    ]
    res.attrs.update(raw.attrs)
    res.attrs["raw_nyquist_hz"] = raw_nyquist_hz(t_raw)
    return res


def sg_window_points(window_s: float, dt: float, polyorder: int = SG_POLYORDER) -> int:
    """Window length in samples: ``round(window_s / dt)`` forced odd and > polyorder."""
    n = int(round(window_s / dt))
    if n % 2 == 0:
        n += 1
    smallest = polyorder + 1 if (polyorder + 1) % 2 == 1 else polyorder + 2
    return max(n, smallest)


def sg_cutoff_hz(window: int, polyorder: int, fs: float) -> float:
    """Compute the -3 dB cut-off frequency of a Savitzky-Golay smoother numerically.

    Parameters
    ----------
    window : int
        Window length in samples (odd).
    polyorder : int
        Polynomial order.
    fs : float
        Sampling frequency [Hz].

    Returns
    -------
    float
        First frequency [Hz] where the magnitude response drops to 1/sqrt(2).
    """
    coeffs = savgol_coeffs(window, polyorder)
    freqs, h = freqz(coeffs, worN=20000, fs=fs)
    below = np.flatnonzero(np.abs(h) <= 1.0 / np.sqrt(2.0))
    if below.size == 0:
        return fs / 2.0
    return float(freqs[below[0]])


def brake_edge_mask(
    brake: np.ndarray, dt: float, margin_s: float = SG_ADAPTIVE_MARGIN_S
) -> np.ndarray:
    """Boolean mask of samples within ``margin_s`` of a brake on/off edge."""
    b = np.asarray(brake).astype(int)
    edges = np.flatnonzero(np.diff(b) != 0) + 1
    mask = np.zeros(b.size, dtype=bool)
    half = int(round(margin_s / dt))
    for e in edges:
        mask[max(0, e - half) : e + half + 1] = True
    return mask


def smooth_speed(
    v_kmh: np.ndarray,
    dt: float = RESAMPLE_DT_S,
    window_s: float = SG_WINDOW_S,
    polyorder: int = SG_POLYORDER,
    brake: np.ndarray | None = None,
    adaptive: bool = False,
    short_window_s: float = SG_ADAPTIVE_WINDOW_S,
    margin_s: float = SG_ADAPTIVE_MARGIN_S,
) -> tuple[np.ndarray, np.ndarray]:
    """Smooth speed and differentiate it with a Savitzky-Golay filter.

    Parameters
    ----------
    v_kmh : numpy.ndarray
        Uniformly sampled speed [km/h].
    dt : float
        Sample step [s].
    window_s : float
        Filter window [s] (converted with :func:`sg_window_points`).
    polyorder : int
        Polynomial order.
    brake : numpy.ndarray, optional
        Resampled brake (0/1); required when ``adaptive`` is True.
    adaptive : bool
        If True, use a shorter window within ``margin_s`` of brake edges (EX-SIG-04).
    short_window_s, margin_s : float
        Short window [s] and edge half-width [s] for the adaptive mode.

    Returns
    -------
    v_ms : numpy.ndarray
        Smoothed speed [m/s].
    a_ms2 : numpy.ndarray
        Longitudinal acceleration [m/s^2].
    """
    v = np.asarray(v_kmh, dtype=float) * KMH_TO_MS
    w = sg_window_points(window_s, dt, polyorder)
    if v.size < w:
        raise ValueError(f"Signal too short ({v.size} samples) for a {w}-point window.")
    vs = savgol_filter(v, w, polyorder, mode="interp")
    a = savgol_filter(v, w, polyorder, deriv=1, delta=dt, mode="interp")
    if adaptive:
        if brake is None:
            raise ValueError("adaptive=True requires the brake signal.")
        ws = sg_window_points(short_window_s, dt, polyorder)
        mask = brake_edge_mask(brake, dt, margin_s)
        vs = np.where(mask, savgol_filter(v, ws, polyorder, mode="interp"), vs)
        a = np.where(mask, savgol_filter(v, ws, polyorder, deriv=1, delta=dt, mode="interp"), a)
    return vs, a
