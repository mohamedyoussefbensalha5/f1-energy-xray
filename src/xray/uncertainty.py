"""Monte Carlo propagation and one-at-a-time sensitivity (EX-INC-01..05)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from xray.config import VehicleConfig
from xray.constants import KMH_TO_MS, LIMITS_2026, RESAMPLE_DT_S, EraLimits
from xray.physics import mguk_power_kw, wheel_power_kw

QUANTILES = (0.10, 0.50, 0.90)
"""Reported percentiles (P10, P50, P90)."""


@dataclass(frozen=True)
class MonteCarloResult:
    """Outcome of a Monte Carlo run.

    Attributes
    ----------
    params : dict of numpy.ndarray
        Drawn ``mass_kg``, ``cda_m2``, ``p_ice_kw``, ``eta_drive`` (length n).
    p_quantiles_kw : numpy.ndarray
        Shape (3, m): P10/P50/P90 of P_K per sample point (NaN off full throttle).
    deployed_mj : numpy.ndarray
        Deployed energy per draw [MJ], shape (n,).
    harvested_ft_mj : numpy.ndarray
        Full-throttle harvest per draw [MJ], shape (n,).
    deployed_mj_q, harvested_ft_mj_q : numpy.ndarray
        P10/P50/P90 of the two energies [MJ].
    seed : int
        Seed used.
    """

    params: dict[str, np.ndarray]
    p_quantiles_kw: np.ndarray
    deployed_mj: np.ndarray
    harvested_ft_mj: np.ndarray
    deployed_mj_q: np.ndarray
    harvested_ft_mj_q: np.ndarray
    seed: int


def sample_parameters(cfg: VehicleConfig, n: int, seed: int) -> dict[str, np.ndarray]:
    """Draw ``n`` independent uniform parameter sets around the nominal config.

    Parameters
    ----------
    cfg : VehicleConfig
        Nominal values and ranges.
    n : int
        Number of draws.
    seed : int
        Seed for :func:`numpy.random.default_rng`.

    Returns
    -------
    dict of numpy.ndarray
        Keys ``mass_kg``, ``cda_m2``, ``p_ice_kw``, ``eta_drive``.
    """
    rng = np.random.default_rng(seed)
    return {
        "mass_kg": cfg.mass_kg + rng.uniform(*cfg.mass_kg_range, n),
        "cda_m2": cfg.cda_m2 * (1.0 + rng.uniform(*cfg.cda_rel_range, n)),
        "p_ice_kw": cfg.p_ice_kw + rng.uniform(*cfg.p_ice_kw_range, n),
        "eta_drive": cfg.eta_drive + rng.uniform(*cfg.eta_range, n),
    }


def run_monte_carlo(
    v_ms: np.ndarray,
    a_ms2: np.ndarray,
    ft_mask: np.ndarray,
    cfg: VehicleConfig,
    limits: EraLimits = LIMITS_2026,
    *,
    dt: float = RESAMPLE_DT_S,
    n: int | None = None,
    seed: int | None = None,
) -> MonteCarloResult:
    """Propagate parameter uncertainty through the inverse model, fully vectorised.

    The (n, m) power matrix is built with broadcasting, so no Python loop over
    draws is needed (EX-NF-01).

    Parameters
    ----------
    v_ms, a_ms2 : numpy.ndarray
        Smoothed speed [m/s] and acceleration [m/s^2].
    ft_mask : numpy.ndarray
        Full-throttle mask.
    cfg : VehicleConfig
        Nominal values and ranges.
    limits : EraLimits
        Clipping bounds.
    dt : float
        Sample step [s].
    n, seed : int, optional
        Override ``cfg.mc_n`` / ``cfg.seed``.

    Returns
    -------
    MonteCarloResult
    """
    n = cfg.mc_n if n is None else int(n)
    seed = cfg.seed if seed is None else int(seed)
    prm = sample_parameters(cfg, n, seed)
    col = {k: v[:, None] for k, v in prm.items()}
    p_wheel = wheel_power_kw(
        np.asarray(v_ms)[None, :],
        np.asarray(a_ms2)[None, :],
        col["mass_kg"],
        cfg.rho,
        col["cda_m2"],
        cfg.crr,
    )
    p_k = mguk_power_kw(
        p_wheel, col["eta_drive"], col["p_ice_kw"], np.asarray(ft_mask)[None, :], limits
    )
    deployed = np.nansum(np.clip(p_k, 0, None), axis=1) * dt / 1000.0
    harvested = np.nansum(np.clip(-p_k, 0, None), axis=1) * dt / 1000.0
    q = np.full((3, p_k.shape[1]), np.nan)
    ft = np.asarray(ft_mask, dtype=bool)
    if ft.any():
        q[:, ft] = np.quantile(p_k[:, ft], QUANTILES, axis=0)
    return MonteCarloResult(
        params=prm,
        p_quantiles_kw=q,
        deployed_mj=deployed,
        harvested_ft_mj=harvested,
        deployed_mj_q=np.quantile(deployed, QUANTILES),
        harvested_ft_mj_q=np.quantile(harvested, QUANTILES),
        seed=seed,
    )


def sensitivity(cfg: VehicleConfig, v_kmh: float = 300.0, a: float = 2.0) -> pd.DataFrame:
    """One-at-a-time sensitivity of P_K at a single operating point (tornado data).

    Each parameter is moved to the low and high end of its Monte Carlo range while
    the others stay nominal. P_K is not clipped here so the raw sensitivity shows.

    Parameters
    ----------
    cfg : VehicleConfig
        Nominal values and ranges.
    v_kmh : float
        Operating speed [km/h].
    a : float
        Operating acceleration [m/s^2].

    Returns
    -------
    pandas.DataFrame
        Columns ``parameter``, ``low``, ``high`` (parameter values),
        ``dp_low_kw``, ``dp_high_kw`` (change of P_K vs nominal) and ``span_kw``,
        sorted by decreasing span.
    """
    v = v_kmh * KMH_TO_MS

    def p_k(mass: float, cda: float, eta: float, p_ice: float) -> float:
        return float(wheel_power_kw(v, a, mass, cfg.rho, cda, cfg.crr) / eta - p_ice)

    nominal = dict(mass=cfg.mass_kg, cda=cfg.cda_m2, eta=cfg.eta_drive, p_ice=cfg.p_ice_kw)
    p0 = p_k(**nominal)
    cases = {
        "CdA": (
            "cda",
            cfg.cda_m2 * (1 + cfg.cda_rel_range[0]),
            cfg.cda_m2 * (1 + cfg.cda_rel_range[1]),
        ),
        "P_ICE": (
            "p_ice",
            cfg.p_ice_kw + cfg.p_ice_kw_range[0],
            cfg.p_ice_kw + cfg.p_ice_kw_range[1],
        ),
        "eta": ("eta", cfg.eta_drive + cfg.eta_range[0], cfg.eta_drive + cfg.eta_range[1]),
        "mass": ("mass", cfg.mass_kg + cfg.mass_kg_range[0], cfg.mass_kg + cfg.mass_kg_range[1]),
    }
    rows = []
    for name, (key, lo, hi) in cases.items():
        dlo = p_k(**{**nominal, key: lo}) - p0
        dhi = p_k(**{**nominal, key: hi}) - p0
        rows.append(
            dict(
                parameter=name,
                low=lo,
                high=hi,
                dp_low_kw=dlo,
                dp_high_kw=dhi,
                span_kw=abs(dhi - dlo),
            )
        )
    df = pd.DataFrame(rows).sort_values("span_kw", ascending=False, ignore_index=True)
    df.attrs.update(v_kmh=v_kmh, a=a, p_nominal_kw=p0)
    return df
