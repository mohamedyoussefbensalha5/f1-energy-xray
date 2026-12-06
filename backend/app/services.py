"""Business logic: run analyses, serialise traces, live validation, sensitivity."""

from __future__ import annotations

import logging
import math
import threading
from dataclasses import asdict
from functools import lru_cache
from typing import Any

import numpy as np
import pandas as pd

from app import db
from app.models import Analysis, LapResult, utcnow
from xray.config import VehicleConfig, load_config
from xray.constants import (
    CUT_MERGE_M,
    FULL_THROTTLE_PCT,
    RESAMPLE_DT_S,
    SG_POLYORDER,
    SG_WINDOW_S,
    STATE_DEADBAND_KW,
    EraLimits,
    limits_for_year,
)
from xray.physics import battery_cut_points, compute_energy_xray, energy_summary
from xray.pipeline import (
    LoadedLaps,
    analyse_laps,
    describe_lap,
    headline,
    headline_driver,
    load_laps,
    load_synthetic_laps,
)
from xray.signal import raw_nyquist_hz, sg_cutoff_hz, sg_window_points
from xray.uncertainty import sensitivity

log = logging.getLogger("xray.api")

_RUN_LOCK = threading.Lock()
"""Analyses run one at a time (downloads and archive clones are not concurrent-safe)."""

TRACE_COLUMNS = (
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
    "x",
    "y",
)


def build_config(year: int, overrides: dict[str, float] | None = None) -> VehicleConfig:
    """Vehicle config of the season with optional overrides."""
    cfg = load_config(year=year)
    return cfg.with_overrides(**overrides) if overrides else cfg


def limits_dict(lim: EraLimits) -> dict[str, float]:
    """Numeric regulation limits as a plain dict."""
    return {k: v for k, v in asdict(lim).items() if isinstance(v, int | float)}


def _clean(value: Any) -> Any:
    if isinstance(value, float | np.floating):
        v = float(value)
        return None if math.isnan(v) or math.isinf(v) else round(v, 4)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.bool_):
        return bool(value)
    return value


def frame_columns(df: pd.DataFrame, columns: tuple[str, ...] = TRACE_COLUMNS) -> dict[str, list]:
    """Column-oriented JSON-safe arrays (NaN -> null, floats rounded)."""
    return {c: [_clean(v) for v in df[c].tolist()] for c in columns if c in df.columns}


def _set(analysis_id: int, **fields: Any) -> None:
    with db.new_session() as s:
        a = s.get(Analysis, analysis_id)
        if a is None:
            return
        for k, v in fields.items():
            setattr(a, k, v)
        s.commit()


def run_analysis(analysis_id: int) -> None:
    """Execute a queued analysis and store its results (runs in a background task)."""
    with _RUN_LOCK:
        with db.new_session() as s:
            a = s.get(Analysis, analysis_id)
            if a is None or a.status not in ("queued", "running"):
                return
            req = dict(
                year=a.year,
                gp=a.gp,
                session=a.session,
                drivers=a.drivers,
                source=a.source_requested,
                synthetic=a.synthetic,
                params=dict(a.params),
            )
        messages: list[str] = []

        def progress(msg: str) -> None:
            messages.append(msg)
            _set(analysis_id, progress="\n".join(messages[-8:]))

        _set(analysis_id, status="running")
        try:
            params = req["params"]
            cfg = build_config(req["year"], params.get("overrides"))
            limits = limits_for_year(req["year"])
            if req["synthetic"]:
                # The simulated "true" car always uses the nominal parameters; overrides
                # only change the estimator's assumptions, which shows their effect.
                loaded: LoadedLaps = load_synthetic_laps(build_config(req["year"]), req["drivers"])
            else:
                loaded = load_laps(
                    req["year"],
                    req["gp"],
                    req["session"],
                    req["drivers"],
                    source=req["source"],
                    log=progress,
                )
            for drv, why in loaded.skipped.items():
                progress(f"Skipped {drv}: {why}")
            if not loaded.laps:
                raise RuntimeError("No lap could be analysed.")
            progress(f"Analysing {len(loaded.laps)} lap(s) from {loaded.source}.")
            results = analyse_laps(
                loaded,
                cfg,
                limits,
                adaptive=params.get("adaptive", False),
                monte_carlo=params.get("monte_carlo", True),
                log=progress,
            )
            with db.new_session() as s:
                a = s.get(Analysis, analysis_id)
                assert a is not None
                for rank, (drv, an) in enumerate(results.items(), start=1):
                    at = an.df.attrs
                    s.add(
                        LapResult(
                            analysis_id=analysis_id,
                            rank=rank,
                            driver=drv,
                            team=str(at.get("team", "")),
                            lap_number=at.get("lap_number"),
                            lap_time_s=_clean(at.get("lap_time_s")),
                            fastest_lap_number=at.get("fastest_lap_number"),
                            fastest_lap_time_s=_clean(at.get("fastest_lap_time_s")),
                            clean_air=at.get("clean_air"),
                            lap_description=describe_lap(at),
                            kpis={k: _clean(v) for k, v in an.kpis.to_dict().items()},
                            warnings=an.warnings,
                            notes=an.notes,
                            cut_points_m=an.cut_points_m,
                            elapsed_s=round(an.elapsed_s, 4),
                            trace=frame_columns(an.df),
                        )
                    )
                a.status, a.finished_at = "done", utcnow()
                a.source_used, a.context = loaded.source, loaded.context
                a.params = {**params, "effective_config": _cfg_dict(cfg)}
                s.commit()
            progress("Done.")
        except Exception as exc:  # report any failure to the user instead of crashing
            log.exception("Analysis %s failed", analysis_id)
            _set(
                analysis_id,
                status="failed",
                error=f"{type(exc).__name__}: {exc}",
                finished_at=utcnow(),
            )


def _cfg_dict(cfg: VehicleConfig) -> dict[str, float]:
    return {
        k: getattr(cfg, k) for k in ("mass_kg", "rho", "cda_m2", "crr", "eta_drive", "p_ice_kw")
    }


def analysis_headline(a: Analysis) -> str | None:
    """Draft headline for the first-ranked lap of a finished analysis."""
    if a.status != "done" or not a.laps:
        return None
    from xray.physics import LapKPIs

    kpis = {
        lap.driver: LapKPIs(**{k: (float("nan") if v is None else v) for k, v in lap.kpis.items()})
        for lap in a.laps
    }
    drv = headline_driver(kpis)
    return headline(kpis[drv], drv, a.context or "", a.synthetic)


def run_sensitivity(
    year: int, v_kmh: float, a: float, overrides: dict[str, float] | None
) -> dict[str, Any]:
    """Tornado data at one operating point."""
    sens = sensitivity(build_config(year, overrides), v_kmh=v_kmh, a=a)
    return {
        "v_kmh": v_kmh,
        "a": a,
        "p_nominal_kw": float(sens.attrs["p_nominal_kw"]),
        "rows": [
            {k: (str(v) if k == "parameter" else float(v)) for k, v in r.items()}
            for r in sens.to_dict("records")
        ],
    }


@lru_cache(maxsize=1)
def run_validation() -> dict[str, Any]:
    """Re-run the known-truth synthetic case (TV-01) live and grade every criterion."""
    from xray.synthetic import SIM_DT_S, simulate_lap

    cfg = load_config()
    lap = simulate_lap(cfg)
    df = compute_energy_xray(lap.raw, cfg)
    kpi = energy_summary(df)

    def phase(name: str) -> pd.DataFrame:
        t0, t1 = lap.phases[name]
        return df[(df["t"] >= t0) & (df["t"] < t1)]

    dep_med = float(np.nanmedian(phase("deploy")["p_elec_kw"]))
    ice_med = float(np.nanmedian(phase("ice_only")["p_elec_kw"]))
    true_dep, true_harv = lap.true_energy_mj("deploy"), lap.true_energy_mj("harvest")
    w = sg_window_points(SG_WINDOW_S, RESAMPLE_DT_S)
    fc = sg_cutoff_hz(w, SG_POLYORDER, 1.0 / RESAMPLE_DT_S)
    nyq = raw_nyquist_hz(lap.raw["Time"])
    cuts = battery_cut_points(df)
    deploy_end = float(lap.truth.loc[lap.truth["phase"] == "deploy", "dist"].iloc[-1])
    order = list(sensitivity(cfg)["parameter"])
    p = df["p_elec_kw"].to_numpy(dtype=float)
    in_bounds = bool(np.nanmin(p) >= -250 and np.nanmax(p) <= 350)

    checks = [
        dict(
            id="deploy_power",
            spec="TV-01",
            label="Deploy-phase median MGU-K power",
            truth="350 kW",
            estimate=f"{dep_med:.1f} kW",
            criterion="within ±5 %",
            passed=abs(dep_med - 350) <= 17.5,
        ),
        dict(
            id="deploy_energy",
            spec="TV-01 / FP1",
            label="Deployed energy",
            truth=f"{true_dep:.2f} MJ",
            estimate=f"{kpi.deployed_mj:.2f} MJ (80 %: {kpi.deployed_p10_mj:.2f}–"
            f"{kpi.deployed_p90_mj:.2f})",
            criterion="within ±5 %",
            passed=abs(kpi.deployed_mj / true_dep - 1) <= 0.05,
        ),
        dict(
            id="ice_only",
            spec="TV-01",
            label="ICE-only phase median MGU-K power",
            truth="0 kW",
            estimate=f"{ice_med:.1f} kW",
            criterion="|P_K| < 10 kW",
            passed=abs(ice_med) < 10,
        ),
        dict(
            id="bounds",
            spec="TV-02",
            label="Power bounds after clipping",
            truth="—",
            estimate=f"{np.nanmin(p):.0f} … {np.nanmax(p):.0f} kW",
            criterion="within [−250, +350] kW",
            passed=in_bounds,
        ),
        dict(
            id="sg_cutoff",
            spec="EX-SIG-03",
            label="Filter −3 dB cut-off",
            truth="—",
            estimate=f"{fc:.3f} Hz (raw Nyquist {nyq:.2f} Hz)",
            criterion="0.6–0.85 Hz and below Nyquist",
            passed=0.6 < fc < 0.85 and fc < nyq,
        ),
        dict(
            id="cut_point",
            spec="EX-MOD-05",
            label="Battery cut point",
            truth=f"{deploy_end:.0f} m",
            estimate=", ".join(f"{c:.0f} m" for c in cuts) or "none",
            criterion=f"one cut within 100 m (merge {CUT_MERGE_M:.0f} m)",
            passed=len(cuts) == 1 and abs(cuts[0] - deploy_end) < 100,
        ),
        dict(
            id="sensitivity",
            spec="EX-INC-05",
            label="Sensitivity ranking",
            truth="—",
            estimate=" > ".join(order),
            criterion="CdA > P_ICE > eta > mass",
            passed=order == ["CdA", "P_ICE", "eta", "mass"],
        ),
        dict(
            id="pre_brake_harvest",
            spec="Known limitation",
            label="Full-throttle harvest just before braking",
            truth=f"{true_harv:.2f} MJ",
            estimate=f"{kpi.harvested_ft_mj:.2f} MJ "
            f"({100 * (kpi.harvested_ft_mj / true_harv - 1):+.0f} %)",
            criterion="over-estimated by the filter, reported to the user",
            passed=kpi.harvested_ft_mj > true_harv and kpi.harvested_ft_pre_brake_mj > 0,
            known_limitation=True,
        ),
    ]
    idx = np.clip(np.round(df["t"].to_numpy() / SIM_DT_S).astype(int), 0, len(lap.truth) - 1)
    out = frame_columns(df, ("t", "dist", "v", "p_elec_kw", "p_lo_kw", "p_hi_kw", "state"))
    out["p_true_kw"] = [_clean(v) for v in lap.truth["p_k_kw"].to_numpy()[idx]]
    return {
        "checks": checks,
        "passed": sum(c["passed"] for c in checks),
        "total": len(checks),
        "columns": out,
        "phases": {k: list(v) for k, v in lap.phases.items()},
    }


def model_constants() -> dict[str, float]:
    """Model choices exposed to the frontend."""
    return {
        "full_throttle_pct": FULL_THROTTLE_PCT,
        "state_deadband_kw": STATE_DEADBAND_KW,
        "resample_dt_s": RESAMPLE_DT_S,
        "sg_window_s": SG_WINDOW_S,
        "sg_polyorder": float(SG_POLYORDER),
    }
