"""Regulation constants and model choices, defined in exactly one place (EX-NF-09).

Regulatory values are grouped per era in :class:`EraLimits` and selected by
season with :func:`limits_for_year`. Module-level ``*_2026`` names mirror the
2026 values for direct import.
"""

from __future__ import annotations

from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Physics
# ---------------------------------------------------------------------------
G_MS2 = 9.81
"""Standard gravity [m/s^2]."""

KMH_TO_MS = 1.0 / 3.6
"""Conversion factor km/h -> m/s."""

# ---------------------------------------------------------------------------
# 2026 power-unit regulations (sources in README, section References)
# ---------------------------------------------------------------------------
P_MGUK_MAX_KW = 350.0
"""Maximum MGU-K deployment power [kW]."""

P_SUPERCLIP_MAX_KW = 250.0
"""Maximum MGU-K harvest while the driver is at full throttle ("super clipping") [kW]."""

DELTA_SOC_MAX_MJ = 4.0
"""Maximum battery state-of-charge swing per lap [MJ]."""

HARVEST_PER_LAP_MAX_MJ = 9.0
"""Upper bound of recoverable energy per lap [MJ] (8.5-9 depending on the track)."""

MIN_MASS_2026_KG = 768.0
"""Minimum car mass incl. driver, without fuel, 2026 [kg]."""

# ---------------------------------------------------------------------------
# 2025-era (2014-2025 power-unit formula) values, so older seasons still run
# ---------------------------------------------------------------------------
P_MGUK_MAX_KW_2025 = 120.0
"""Maximum MGU-K power, 2014-2025 [kW] (deploy and harvest)."""

DELTA_SOC_MAX_MJ_2025 = 4.0
"""Maximum ES state-of-charge swing per lap, 2014-2025 [MJ]."""

HARVEST_PER_LAP_MAX_MJ_2025 = 2.0
"""Maximum MGU-K -> ES energy per lap, 2014-2025 [MJ] (MGU-H not included)."""

MIN_MASS_2025_KG = 800.0
"""Minimum car mass incl. driver, without fuel, 2025 [kg]."""

FIRST_YEAR_2026_ERA = 2026
"""First season of the 2026 power-unit regulations."""

# ---------------------------------------------------------------------------
# Model choices (not regulations)
# ---------------------------------------------------------------------------
FULL_THROTTLE_PCT = 98.0
"""Throttle threshold [%] above which the driver is considered flat out."""

STATE_DEADBAND_KW = 30.0
"""|P_K| below this value [kW] is classified as ICE only."""

RESAMPLE_DT_S = 0.1
"""Uniform resampling step [s] (10 Hz)."""

SG_WINDOW_S = 1.5
"""Savitzky-Golay window length [s]."""

SG_POLYORDER = 2
"""Savitzky-Golay polynomial order."""

SG_ADAPTIVE_WINDOW_S = 0.7
"""Shorter Savitzky-Golay window [s] used near brake edges when ``adaptive=True``."""

SG_ADAPTIVE_MARGIN_S = 0.5
"""Half-width [s] of the zone around brake on/off edges using the short window."""

CUT_MIN_SPEED_KMH = 250.0
"""Minimum speed [km/h] for a deploy -> non-deploy transition to count as a battery cut."""

CUT_MERGE_M = 150.0
"""Battery cuts closer than this distance [m] are merged."""

A_PLAUSIBLE_MAX_MS2 = 60.0
"""A raw-sample speed change faster than this [m/s^2] (~6 g) that ends a frozen run of at
least ``FROZEN_MIN_S`` is a telemetry artifact (frozen channel followed by a jump)."""

A_IMPOSSIBLE_MS2 = 100.0
"""A raw-sample speed change faster than this [m/s^2] (~10 g) is an artifact on its own.
Between the two limits, single jittery sample pairs in heavy braking are left alone."""

THROTTLE_VALID_MAX_PCT = 100.0
"""Throttle readings above this [%] are invalid. In FastF1 data they mark frozen channels:
on 2026 Monza and Suzuka qualifying 96 % of such samples lie inside frozen segments."""

MIN_VALID_DATA_PCT = 90.0
"""Below this share of valid telemetry [% of lap time] a lap estimate is reported as
incomplete and not comparable with other laps."""

FROZEN_MIN_S = 0.5
"""Minimum duration [s] of identical speed values before a jump to call it frozen."""

PRE_BRAKE_FLAG_S = 1.0
"""Full-throttle harvest within this time [s] before a brake onset is flagged as
possibly over-estimated (filter blends it with braking deceleration)."""


@dataclass(frozen=True)
class EraLimits:
    """Regulation limits of one power-unit era.

    Attributes
    ----------
    name : str
        Human-readable era label.
    p_deploy_max_kw : float
        Maximum MGU-K deployment power [kW].
    p_harvest_ft_max_kw : float
        Maximum MGU-K harvest power at full throttle [kW] (positive number).
    delta_soc_max_mj : float
        Maximum state-of-charge swing per lap [MJ].
    harvest_per_lap_max_mj : float
        Maximum recoverable energy per lap [MJ].
    min_mass_kg : float
        Minimum car mass [kg].
    """

    name: str
    p_deploy_max_kw: float
    p_harvest_ft_max_kw: float
    delta_soc_max_mj: float
    harvest_per_lap_max_mj: float
    min_mass_kg: float


LIMITS_2026 = EraLimits(
    name="2026",
    p_deploy_max_kw=P_MGUK_MAX_KW,
    p_harvest_ft_max_kw=P_SUPERCLIP_MAX_KW,
    delta_soc_max_mj=DELTA_SOC_MAX_MJ,
    harvest_per_lap_max_mj=HARVEST_PER_LAP_MAX_MJ,
    min_mass_kg=MIN_MASS_2026_KG,
)

LIMITS_2025 = EraLimits(
    name="2014-2025",
    p_deploy_max_kw=P_MGUK_MAX_KW_2025,
    p_harvest_ft_max_kw=P_MGUK_MAX_KW_2025,
    delta_soc_max_mj=DELTA_SOC_MAX_MJ_2025,
    harvest_per_lap_max_mj=HARVEST_PER_LAP_MAX_MJ_2025,
    min_mass_kg=MIN_MASS_2025_KG,
)


def limits_for_year(year: int) -> EraLimits:
    """Return the regulation limits applicable to a season.

    Parameters
    ----------
    year : int
        Championship season.

    Returns
    -------
    EraLimits
        2026-era limits for ``year >= 2026``, 2014-2025-era limits otherwise.
    """
    return LIMITS_2026 if year >= FIRST_YEAR_2026_ERA else LIMITS_2025
