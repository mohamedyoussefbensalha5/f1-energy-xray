"""Figures: lap X-ray, track map, driver comparison, tornado (EX-VIS-01..04, 06).

Every figure has units on each axis, a legend and the disclaimer in its footer.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.collections import LineCollection
from matplotlib.figure import Figure
from matplotlib.patches import Patch

from xray import DISCLAIMER
from xray.constants import LIMITS_2026
from xray.physics import (
    STATE_BRAKE_PART,
    STATE_DEPLOY,
    STATE_HARVEST_FT,
    STATE_ICE_ONLY,
    LapKPIs,
)

STATE_COLORS = {
    STATE_DEPLOY: "#1f9e5a",
    STATE_HARVEST_FT: "#d62728",
    STATE_ICE_ONLY: "#7f7f7f",
    STATE_BRAKE_PART: "#c7c7c7",
}
STATE_LABELS = {
    STATE_DEPLOY: "Deploy (MGU-K > +30 kW)",
    STATE_HARVEST_FT: "Harvest at full throttle",
    STATE_ICE_ONLY: "ICE only (|MGU-K| <= 30 kW)",
    STATE_BRAKE_PART: "Braking / part throttle (not observed)",
}
DRIVER_COLORS = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00"]
DRIVER_STYLES = ["-", "--", "-.", ":", "-", "--"]
DPI = 200


def _footer(fig: Figure, synthetic: bool = False, source: str = "") -> None:
    text = DISCLAIMER + "  All values are model estimates."
    if source:
        text = source + "  " + text
    if synthetic:
        text = "SYNTHETIC DATA (forward simulation, not a real lap).  " + text
    fig.text(0.5, 0.005, text, ha="center", va="bottom", fontsize=6.5, color="#555555", wrap=True)


def _state_legend() -> list[Patch]:
    return [Patch(color=STATE_COLORS[s], label=STATE_LABELS[s]) for s in STATE_COLORS]


def _save(fig: Figure, path: str | Path | None) -> None:
    if path is not None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(path, dpi=DPI, bbox_inches="tight")


def _colored_line(ax: plt.Axes, x: np.ndarray, y: np.ndarray, states: np.ndarray) -> None:
    pts = np.column_stack([x, y]).reshape(-1, 1, 2)
    segs = np.concatenate([pts[:-1], pts[1:]], axis=1)
    colors = [STATE_COLORS.get(s, "#000000") for s in states[:-1]]
    ax.add_collection(LineCollection(segs, colors=colors, linewidths=2.2))
    ax.set_xlim(np.nanmin(x), np.nanmax(x))
    pad = 0.05 * (np.nanmax(y) - np.nanmin(y) + 1e-9)
    ax.set_ylim(np.nanmin(y) - pad, np.nanmax(y) + pad)


def plot_lap_xray(df: pd.DataFrame, title: str = "", path: str | Path | None = None) -> Figure:
    """Three stacked panels vs distance: speed by state, MGU-K power with band, pedals."""
    lim = df.attrs.get("limits", LIMITS_2026)
    synthetic = bool(df.attrs.get("synthetic", False))
    d = df["dist"].to_numpy()
    fig, axes = plt.subplots(
        3, 1, figsize=(11, 8.5), sharex=True, gridspec_kw=dict(height_ratios=[1.1, 1.3, 0.7])
    )
    ax = axes[0]
    _colored_line(ax, d, df["v"].to_numpy(), df["state"].to_numpy())
    ax.set_ylabel("Speed [km/h]")
    ax.legend(handles=_state_legend(), loc="lower right", fontsize=7, ncol=2)
    ax.grid(alpha=0.3)

    ax = axes[1]
    band = "P10-P90 band (Monte Carlo)" if df.attrs.get("mc") is not None else "no Monte Carlo"
    ax.fill_between(
        d,
        df["p_lo_kw"],
        df["p_hi_kw"],
        color=STATE_COLORS[STATE_DEPLOY],
        alpha=0.25,
        label=f"80 % {band}",
        linewidth=0,
    )
    ax.plot(d, df["p_elec_kw"], color="#1b1b1b", lw=1.2, label="Estimate (nominal parameters)")
    ax.axhline(
        lim.p_deploy_max_kw,
        color=STATE_COLORS[STATE_DEPLOY],
        ls="--",
        lw=1,
        label=f"MGU-K deploy limit +{lim.p_deploy_max_kw:.0f} kW",
    )
    ax.axhline(
        -lim.p_harvest_ft_max_kw,
        color=STATE_COLORS[STATE_HARVEST_FT],
        ls="--",
        lw=1,
        label=f"Full-throttle harvest limit -{lim.p_harvest_ft_max_kw:.0f} kW",
    )
    ax.axhline(0, color="#999999", lw=0.6)
    ax.set_ylabel("MGU-K power [kW]")
    ax.legend(loc="lower left", fontsize=7, ncol=2)
    ax.grid(alpha=0.3)

    ax = axes[2]
    ax.plot(d, df["throttle"], color="#0072B2", lw=1.2, label="Throttle [%]")
    ax.fill_between(
        d,
        0,
        df["brake"].to_numpy() * 100.0,
        step="mid",
        color="#d62728",
        alpha=0.35,
        label="Brake on (0/100)",
        linewidth=0,
    )
    ax.set_ylabel("Pedal [%]")
    ax.set_xlabel("Distance [m]")
    ax.set_ylim(-5, 110)
    ax.legend(loc="lower left", fontsize=7, ncol=2)
    ax.grid(alpha=0.3)

    fig.suptitle(title or "Energy X-Ray (estimate)", fontsize=12)
    fig.tight_layout(rect=(0, 0.03, 1, 0.97))
    _footer(fig, synthetic, str(df.attrs.get("source", "")))
    _save(fig, path)
    return fig


def plot_track_map(df: pd.DataFrame, title: str = "", path: str | Path | None = None) -> Figure:
    """Track map (X/Y in metres) coloured by estimated energy state."""
    if not {"x", "y"} <= set(df.columns):
        raise KeyError("Track map needs 'x' and 'y' columns.")
    fig, ax = plt.subplots(figsize=(7.5, 7))
    _colored_line(ax, df["x"].to_numpy(), df["y"].to_numpy(), df["state"].to_numpy())
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("X [m]")
    ax.set_ylabel("Y [m]")
    ax.legend(handles=_state_legend(), loc="lower right", fontsize=7)
    ax.grid(alpha=0.2)
    ax.set_title(title or "Estimated energy state along the lap")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    _footer(fig, bool(df.attrs.get("synthetic", False)), str(df.attrs.get("source", "")))
    _save(fig, path)
    return fig


def kpi_table(kpis: Mapping[str, LapKPIs]) -> pd.DataFrame:
    """Format KPIs per driver into a display table."""
    rows = []
    for drv, k in kpis.items():
        rng = (
            f"{k.deployed_p10_mj:.2f}-{k.deployed_p90_mj:.2f}"
            if np.isfinite(k.deployed_p10_mj)
            else "n/a"
        )
        rows.append(
            {
                "Driver": drv,
                "Lap [s]": f"{k.lap_time_s:.3f}",
                "Deployed [MJ]": f"{k.deployed_mj:.2f}",
                "Deployed P10-P90 [MJ]": rng,
                "FT harvest [MJ]": f"{k.harvested_ft_mj:.2f}",
                "Deploy [%]": f"{k.pct_deploy:.0f}",
                "ICE only [%]": f"{k.pct_ice_only:.0f}",
                "FT harvest [%]": f"{k.pct_harvest_ft:.0f}",
                "Brake/part [%]": f"{k.pct_brake_part:.0f}",
            }
        )
    return pd.DataFrame(rows)


def plot_driver_comparison(
    results: Mapping[str, pd.DataFrame],
    kpis: Mapping[str, LapKPIs],
    title: str = "",
    path: str | Path | None = None,
) -> Figure:
    """MGU-K power vs distance for several drivers, plus a KPI table."""
    fig, (ax, axt) = plt.subplots(2, 1, figsize=(11, 7.5), gridspec_kw=dict(height_ratios=[2.2, 1]))
    synthetic = False
    source = ""
    lim = LIMITS_2026
    for i, (drv, df) in enumerate(results.items()):
        synthetic |= bool(df.attrs.get("synthetic", False))
        source = source or str(df.attrs.get("source", ""))
        lim = df.attrs.get("limits", lim)
        ax.plot(
            df["dist"],
            df["p_elec_kw"],
            color=DRIVER_COLORS[i % len(DRIVER_COLORS)],
            ls=DRIVER_STYLES[i % len(DRIVER_STYLES)],
            lw=1.3,
            label=drv,
        )
    ax.axhline(
        lim.p_deploy_max_kw,
        color="#555555",
        ls="--",
        lw=0.8,
        label=f"Deploy limit +{lim.p_deploy_max_kw:.0f} kW",
    )
    ax.axhline(
        -lim.p_harvest_ft_max_kw,
        color="#555555",
        ls=":",
        lw=0.8,
        label=f"FT harvest limit -{lim.p_harvest_ft_max_kw:.0f} kW",
    )
    ax.set_xlabel("Distance [m]")
    ax.set_ylabel("MGU-K power estimate [kW]")
    ax.legend(fontsize=7, ncol=3, loc="lower left")
    ax.grid(alpha=0.3)
    axt.axis("off")
    tab = kpi_table(kpis)
    table = axt.table(
        cellText=tab.values, colLabels=list(tab.columns), loc="center", cellLoc="center"
    )
    table.auto_set_font_size(False)
    table.set_fontsize(7)
    table.scale(1, 1.3)
    fig.suptitle(title or "Driver comparison (estimates)", fontsize=12)
    fig.tight_layout(rect=(0, 0.03, 1, 0.97))
    _footer(fig, synthetic, source)
    _save(fig, path)
    return fig


def plot_tornado(sens: pd.DataFrame, title: str = "", path: str | Path | None = None) -> Figure:
    """Tornado chart of one-at-a-time P_K sensitivity."""
    s = sens.iloc[::-1]
    fig, ax = plt.subplots(figsize=(8, 4.2))
    y = np.arange(len(s))
    ax.barh(y, s["dp_low_kw"], color="#0072B2", label="Parameter at low end of range")
    ax.barh(y, s["dp_high_kw"], color="#E69F00", label="Parameter at high end of range")
    ax.set_yticks(y, s["parameter"])
    ax.axvline(0, color="black", lw=0.8)
    ax.set_xlabel("Change of estimated MGU-K power [kW]")
    ax.set_ylabel("Parameter")
    ax.legend(fontsize=8, loc="lower right")
    ax.grid(axis="x", alpha=0.3)
    v, a = sens.attrs.get("v_kmh", np.nan), sens.attrs.get("a", np.nan)
    ax.set_title(title or f"Sensitivity at {v:.0f} km/h, {a:.1f} m/s$^2$")
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    _footer(fig)
    _save(fig, path)
    return fig
