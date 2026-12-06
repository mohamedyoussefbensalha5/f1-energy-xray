"""Inverse (backward-facing) longitudinal model, state classification and KPIs.

EX-MOD-01..06. The model is::

    P_wheel = (m a + 1/2 rho CdA v^2 + Crr m g) v
    P_K     = P_wheel / eta - P_ICE      (full throttle and no brake only, else NaN)
    P_K     = clip(P_K, -P_harvest_ft_max, +P_deploy_max)
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from xray.config import VehicleConfig
from xray.constants import (
    CUT_MERGE_M,
    CUT_MIN_SPEED_KMH,
    FULL_THROTTLE_PCT,
    G_MS2,
    LIMITS_2026,
    PRE_BRAKE_FLAG_S,
    RESAMPLE_DT_S,
    SG_WINDOW_S,
    STATE_DEADBAND_KW,
    EraLimits,
)
from xray.signal import resample_lap, sg_window_points, smooth_speed

STATE_DEPLOY = "deploy"
STATE_ICE_ONLY = "ice_only"
STATE_HARVEST_FT = "harvest_ft"
STATE_BRAKE_PART = "brake_part"
STATES = (STATE_DEPLOY, STATE_ICE_ONLY, STATE_HARVEST_FT, STATE_BRAKE_PART)

OUTPUT_COLUMNS = [
    "t",
    "dist",
    "v",
    "a",
    "throttle",
    "brake",
    "p_elec_kw",
    "p_lo_kw",
    "p_hi_kw",
    "state",
]
"""Public output columns (spec section 7.2). Units: t [s], dist [m], v [km/h],
a [m/s^2], throttle [%], brake [0/1], powers [kW]."""


class BoundsViolationError(AssertionError):
    """Raised if an estimated MGU-K power escapes the regulation bounds (a bug)."""


def full_throttle_mask(
    throttle: np.ndarray, brake: np.ndarray, threshold_pct: float = FULL_THROTTLE_PCT
) -> np.ndarray:
    """Return True where throttle >= threshold and the brake is released."""
    return (np.asarray(throttle, dtype=float) >= threshold_pct) & (np.asarray(brake) == 0)


def wheel_power_kw(
    v_ms: np.ndarray,
    a_ms2: np.ndarray,
    mass_kg: float | np.ndarray,
    rho: float | np.ndarray,
    cda_m2: float | np.ndarray,
    crr: float | np.ndarray,
) -> np.ndarray:
    """Tractive power at the wheels [kW] from longitudinal dynamics.

    All arguments broadcast, so parameters of shape ``(n, 1)`` against signals of
    shape ``(m,)`` return an ``(n, m)`` array (used by the Monte Carlo).
    """
    force = mass_kg * a_ms2 + 0.5 * rho * cda_m2 * v_ms**2 + crr * mass_kg * G_MS2
    return force * v_ms / 1000.0


def mguk_power_kw(
    p_wheel_kw: np.ndarray,
    eta: float | np.ndarray,
    p_ice_kw: float | np.ndarray,
    ft_mask: np.ndarray,
    limits: EraLimits = LIMITS_2026,
) -> np.ndarray:
    """Estimated MGU-K power [kW], NaN outside full throttle, clipped to regulation bounds.

    Positive = deployment, negative = harvest at full throttle ("super clipping").
    """
    p_k = p_wheel_kw / eta - p_ice_kw
    p_k = np.where(ft_mask, p_k, np.nan)
    return np.clip(p_k, -limits.p_harvest_ft_max_kw, limits.p_deploy_max_kw)


def assert_within_bounds(p_k_kw: np.ndarray, limits: EraLimits = LIMITS_2026) -> None:
    """Raise :class:`BoundsViolationError` if any finite P_K is outside the bounds."""
    p = np.asarray(p_k_kw, dtype=float)
    p = p[np.isfinite(p)]
    if p.size and (
        p.min() < -limits.p_harvest_ft_max_kw - 1e-9 or p.max() > limits.p_deploy_max_kw + 1e-9
    ):
        raise BoundsViolationError(
            f"P_K outside [{-limits.p_harvest_ft_max_kw}, {limits.p_deploy_max_kw}] kW: "
            f"min={p.min():.1f}, max={p.max():.1f}"
        )


def classify_states(p_k_kw: np.ndarray, deadband_kw: float = STATE_DEADBAND_KW) -> np.ndarray:
    """Classify each sample into deploy / ice_only / harvest_ft / brake_part.

    NaN power (not at full throttle) maps to ``brake_part``.
    """
    p = np.asarray(p_k_kw, dtype=float)
    states = np.full(p.shape, STATE_BRAKE_PART, dtype=object)
    fin = np.isfinite(p)
    states[fin & (p > deadband_kw)] = STATE_DEPLOY
    states[fin & (p < -deadband_kw)] = STATE_HARVEST_FT
    states[fin & (np.abs(p) <= deadband_kw)] = STATE_ICE_ONLY
    return states


def compute_energy_xray(
    telemetry: pd.DataFrame,
    cfg: VehicleConfig,
    limits: EraLimits = LIMITS_2026,
    *,
    dt: float = RESAMPLE_DT_S,
    adaptive: bool = False,
    monte_carlo: bool = True,
    mc_n: int | None = None,
    seed: int | None = None,
) -> pd.DataFrame:
    """Run the full Energy X-Ray pipeline on one lap.

    Parameters
    ----------
    telemetry : pandas.DataFrame
        Raw FastF1-like car data (``Time``, ``Distance``, ``Speed``, ``Throttle``,
        ``Brake``; optional ``X``, ``Y``...).
    cfg : VehicleConfig
        Vehicle assumptions.
    limits : EraLimits
        Regulation bounds used for clipping.
    dt : float
        Resampling step [s].
    adaptive : bool
        Shorten the filter window near brake edges (EX-SIG-04).
    monte_carlo : bool
        Fill ``p_lo_kw`` / ``p_hi_kw`` with the Monte Carlo P10/P90. If False,
        both equal the nominal estimate.
    mc_n, seed : int, optional
        Override the configured number of draws / seed.

    Returns
    -------
    pandas.DataFrame
        :data:`OUTPUT_COLUMNS` plus ``p_wheel_kw`` (and ``x``, ``y`` when present).
        ``p_elec_kw`` is the nominal-parameter estimate. ``attrs`` hold ``dt``,
        ``limits``, ``mc`` (a :class:`xray.uncertainty.MonteCarloResult` or None)
        and the raw-data Nyquist frequency.
    """
    rs = resample_lap(telemetry, dt=dt)
    v_ms, a = smooth_speed(
        rs["v_kmh"].to_numpy(), dt, brake=rs["brake"].to_numpy(), adaptive=adaptive
    )
    ft = full_throttle_mask(rs["throttle"].to_numpy(), rs["brake"].to_numpy())
    # Exclude telemetry artifacts, widened by half the filter window they contaminate.
    bad = rs["implausible"].to_numpy(dtype=bool)
    half = sg_window_points(SG_WINDOW_S, dt) // 2
    bad_wide = np.convolve(bad.astype(int), np.ones(2 * half + 1, dtype=int), "same") > 0
    ft &= ~bad_wide
    p_wheel = wheel_power_kw(v_ms, a, cfg.mass_kg, cfg.rho, cfg.cda_m2, cfg.crr)
    p_k = mguk_power_kw(p_wheel, cfg.eta_drive, cfg.p_ice_kw, ft, limits)
    assert_within_bounds(p_k, limits)

    out = pd.DataFrame(
        {
            "t": rs["t"].to_numpy() - rs["t"].iloc[0],
            "dist": rs["dist"].to_numpy(),
            "v": v_ms * 3.6,
            "a": a,
            "throttle": rs["throttle"].to_numpy(),
            "brake": rs["brake"].to_numpy(),
            "p_elec_kw": p_k,
            "p_lo_kw": p_k.copy(),
            "p_hi_kw": p_k.copy(),
            "state": classify_states(p_k),
            "p_wheel_kw": p_wheel,
        }
    )
    for c in ("x", "y"):
        if c in rs.columns:
            out[c] = rs[c].to_numpy()
    out.attrs.update(telemetry.attrs)
    out.attrs.update(
        dt=dt,
        limits=limits,
        adaptive=adaptive,
        mc=None,
        raw_nyquist_hz=rs.attrs["raw_nyquist_hz"],
        implausible_s=float(bad.sum() * dt),
        implausible_dist_m=(
            (float(out["dist"][bad].min()), float(out["dist"][bad].max())) if bad.any() else None
        ),
    )

    if monte_carlo:
        from xray.uncertainty import run_monte_carlo  # local import avoids a cycle

        res = run_monte_carlo(v_ms, a, ft, cfg, limits, dt=dt, n=mc_n, seed=seed)
        out["p_lo_kw"] = res.p_quantiles_kw[0]
        out["p_hi_kw"] = res.p_quantiles_kw[2]
        out.attrs["mc"] = res
    return out


@dataclass(frozen=True)
class LapKPIs:
    """Energy KPIs of one lap (all energies are estimates).

    Attributes
    ----------
    deployed_mj : float
        Sum of positive P_K over the lap [MJ].
    harvested_ft_mj : float
        Harvest observed at full throttle [MJ]; braking harvest is not observable.
    harvested_ft_pre_brake_mj : float
        Part of ``harvested_ft_mj`` within ``PRE_BRAKE_FLAG_S`` of a brake onset,
        likely over-estimated (filter blending, known limitation).
    pct_deploy, pct_ice_only, pct_harvest_ft, pct_brake_part : float
        Share of lap time in each state [%].
    lap_time_s : float
        Lap time [s].
    deployed_p10_mj, deployed_p50_mj, deployed_p90_mj : float
        Monte Carlo percentiles of deployed energy (NaN without Monte Carlo).
    harvested_ft_p10_mj, harvested_ft_p90_mj : float
        Monte Carlo percentiles of full-throttle harvest (NaN without Monte Carlo).
    valid_data_pct : float
        Share of the lap time with valid telemetry [%] (artifacts excluded).
    """

    deployed_mj: float
    harvested_ft_mj: float
    harvested_ft_pre_brake_mj: float
    pct_deploy: float
    pct_ice_only: float
    pct_harvest_ft: float
    pct_brake_part: float
    lap_time_s: float
    deployed_p10_mj: float = float("nan")
    deployed_p50_mj: float = float("nan")
    deployed_p90_mj: float = float("nan")
    harvested_ft_p10_mj: float = float("nan")
    harvested_ft_p90_mj: float = float("nan")
    valid_data_pct: float = 100.0

    def to_dict(self) -> dict[str, float]:
        """Return the KPIs as a plain dict."""
        return asdict(self)


def _dt_of(df: pd.DataFrame) -> float:
    if "dt" in df.attrs:
        return float(df.attrs["dt"])
    return float(np.median(np.diff(df["t"].to_numpy())))


def pre_brake_mask(df: pd.DataFrame, window_s: float = PRE_BRAKE_FLAG_S) -> np.ndarray:
    """Mask of samples within ``window_s`` before a brake onset."""
    dt = _dt_of(df)
    b = df["brake"].to_numpy().astype(int)
    onsets = np.flatnonzero(np.diff(b) == 1) + 1
    mask = np.zeros(b.size, dtype=bool)
    n = int(round(window_s / dt))
    for i in onsets:
        mask[max(0, i - n) : i] = True
    return mask


def energy_summary(df: pd.DataFrame) -> LapKPIs:
    """Compute lap energy KPIs from :func:`compute_energy_xray` output.

    Energy = sum(max(P_K, 0)) * dt / 1000 (kJ -> MJ).
    """
    dt = _dt_of(df)
    p = df["p_elec_kw"].to_numpy(dtype=float)
    deployed = float(np.nansum(np.clip(p, 0, None)) * dt / 1000.0)
    harvest_power = np.clip(-p, 0, None)
    harvested = float(np.nansum(harvest_power) * dt / 1000.0)
    pre = float(np.nansum(np.where(pre_brake_mask(df), harvest_power, 0.0)) * dt / 1000.0)
    counts = df["state"].value_counts(normalize=True) * 100.0
    lap_time = float(df.attrs.get("lap_time_s") or (df["t"].iloc[-1] - df["t"].iloc[0] + dt))
    kw: dict[str, float] = {}
    mc = df.attrs.get("mc")
    if mc is not None:
        kw = dict(
            deployed_p10_mj=float(mc.deployed_mj_q[0]),
            deployed_p50_mj=float(mc.deployed_mj_q[1]),
            deployed_p90_mj=float(mc.deployed_mj_q[2]),
            harvested_ft_p10_mj=float(mc.harvested_ft_mj_q[0]),
            harvested_ft_p90_mj=float(mc.harvested_ft_mj_q[2]),
        )
    return LapKPIs(
        deployed_mj=deployed,
        harvested_ft_mj=harvested,
        harvested_ft_pre_brake_mj=pre,
        pct_deploy=float(counts.get(STATE_DEPLOY, 0.0)),
        pct_ice_only=float(counts.get(STATE_ICE_ONLY, 0.0)),
        pct_harvest_ft=float(counts.get(STATE_HARVEST_FT, 0.0)),
        pct_brake_part=float(counts.get(STATE_BRAKE_PART, 0.0)),
        lap_time_s=lap_time,
        valid_data_pct=_valid_pct(df, dt),
        **kw,
    )


def _valid_pct(df: pd.DataFrame, dt: float) -> float:
    span = float(df["t"].iloc[-1] - df["t"].iloc[0] + dt)
    bad = float(df.attrs.get("implausible_s", 0.0))
    return max(0.0, 100.0 * (1.0 - bad / span)) if span > 0 else 100.0


def battery_cut_points(
    df: pd.DataFrame, min_speed_kmh: float = CUT_MIN_SPEED_KMH, merge_m: float = CUT_MERGE_M
) -> np.ndarray:
    """Distances [m] where deployment stops at high speed ("battery cut").

    A cut is a transition from ``deploy`` to ``ice_only`` or ``harvest_ft`` while
    speed exceeds ``min_speed_kmh``. Cuts closer than ``merge_m`` to the previous
    kept cut are merged (the first one is kept).
    """
    st = df["state"].to_numpy()
    v = df["v"].to_numpy(dtype=float)
    d = df["dist"].to_numpy(dtype=float)
    prev, cur = st[:-1], st[1:]
    hit = (
        (prev == STATE_DEPLOY)
        & np.isin(cur, [STATE_ICE_ONLY, STATE_HARVEST_FT])
        & (v[1:] > min_speed_kmh)
    )
    cuts: list[float] = []
    for x in d[1:][hit]:
        if not cuts or x - cuts[-1] >= merge_m:
            cuts.append(float(x))
    return np.asarray(cuts)
