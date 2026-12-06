"""Regulation consistency checks and data-quality notes (EX-MOD-06)."""

from __future__ import annotations

import pandas as pd

from xray.constants import (
    A_PLAUSIBLE_MAX_MS2,
    LIMITS_2026,
    MIN_VALID_DATA_PCT,
    PRE_BRAKE_FLAG_S,
    EraLimits,
)
from xray.physics import BoundsViolationError, assert_within_bounds, energy_summary


def _limits(result: pd.DataFrame, limits: EraLimits | None) -> EraLimits:
    if limits is not None:
        return limits
    return result.attrs.get("limits", LIMITS_2026)


def check_regulation(result: pd.DataFrame, limits: EraLimits | None = None) -> list[str]:
    """Compare a lap estimate with the regulation limits.

    Parameters
    ----------
    result : pandas.DataFrame
        Output of :func:`xray.physics.compute_energy_xray`.
    limits : EraLimits, optional
        Defaults to ``result.attrs["limits"]`` or the 2026 limits.

    Returns
    -------
    list of str
        Human-readable warnings; empty when nothing looks inconsistent.
    """
    lim = _limits(result, limits)
    kpi = energy_summary(result)
    warnings: list[str] = []

    net = kpi.deployed_mj - kpi.harvested_ft_mj
    if net > lim.delta_soc_max_mj:
        warnings.append(
            f"Possible inconsistency: estimated deployment ({kpi.deployed_mj:.2f} MJ) minus "
            f"observed full-throttle harvest ({kpi.harvested_ft_mj:.2f} MJ) = {net:.2f} MJ, "
            f"above the {lim.delta_soc_max_mj:.1f} MJ state-of-charge swing limit. Braking "
            f"harvest is not observed; at least {net - lim.delta_soc_max_mj:.2f} MJ would have "
            "to come from braking for the estimate to be consistent."
        )
    if kpi.harvested_ft_mj > lim.harvest_per_lap_max_mj:
        warnings.append(
            f"Possible inconsistency: estimated full-throttle harvest ({kpi.harvested_ft_mj:.2f} "
            f"MJ) exceeds the {lim.harvest_per_lap_max_mj:.1f} MJ per-lap recovery limit, "
            "before even counting braking harvest."
        )
    for col in ("p_elec_kw", "p_lo_kw", "p_hi_kw"):
        try:
            assert_within_bounds(result[col].to_numpy(), lim)
        except BoundsViolationError as exc:
            warnings.append(f"BUG: {col} out of regulation bounds after clipping ({exc}).")
    return warnings


def data_quality_notes(result: pd.DataFrame) -> list[str]:
    """Report known estimation limitations that apply to this lap.

    Currently flags full-throttle harvest just before braking, which the speed
    filter blends with the braking deceleration and therefore over-estimates.
    """
    kpi = energy_summary(result)
    notes: list[str] = []
    if kpi.valid_data_pct < MIN_VALID_DATA_PCT:
        notes.append(
            f"INCOMPLETE LAP: only {kpi.valid_data_pct:.0f} % of the lap has valid telemetry "
            f"(minimum {MIN_VALID_DATA_PCT:.0f} %). Energy totals are not comparable with other "
            "laps; prefer another lap of this driver."
        )
    bad_s = float(result.attrs.get("implausible_s", 0.0))
    if bad_s > 0.0:
        d0, d1 = result.attrs.get("implausible_dist_m") or (float("nan"), float("nan"))
        notes.append(
            f"{bad_s:.1f} s of telemetry around {d0:.0f}-{d1:.0f} m flagged as implausible "
            f"(frozen channel: throttle reading above 100 % or speed jump above "
            f"{A_PLAUSIBLE_MAX_MS2:.0f} m/s^2) and excluded "
            "from the estimate; lap distance after it may be offset."
        )
    if kpi.harvested_ft_pre_brake_mj > 0.0:
        share = 100.0 * kpi.harvested_ft_pre_brake_mj / max(kpi.harvested_ft_mj, 1e-12)
        notes.append(
            f"{kpi.harvested_ft_pre_brake_mj:.2f} MJ ({share:.0f} %) of the full-throttle harvest "
            f"lies within {PRE_BRAKE_FLAG_S:.1f} s before a brake onset and is likely "
            "over-estimated: the speed filter blends it with the braking deceleration."
        )
    return notes
