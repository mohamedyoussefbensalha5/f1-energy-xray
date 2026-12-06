"""Health and metadata endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Query

from app.schemas import MetaOut
from app.security import admin_token
from app.services import build_config, limits_dict, model_constants
from xray import DISCLAIMER, __version__
from xray.constants import limits_for_year

router = APIRouter(prefix="/api", tags=["meta"])

STATES = {
    "deploy": {"label": "Deploy (MGU-K > +30 kW)", "color": "#1f9e5a"},
    "harvest_ft": {"label": "Harvest at full throttle", "color": "#d62728"},
    "ice_only": {"label": "ICE only (|MGU-K| ≤ 30 kW)", "color": "#7f7f7f"},
    "brake_part": {"label": "Braking / part throttle (not observed)", "color": "#c7c7c7"},
}


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok", "version": __version__}


@router.get("/meta", response_model=MetaOut)
def meta(year: int = Query(2026, ge=2018, le=2030)) -> MetaOut:
    """Regulation limits, vehicle assumptions with provenance, colours and data sources."""
    cfg = build_config(year)
    lim = limits_for_year(year)
    vehicle = {
        k: getattr(cfg, k)
        for k in ("mass_kg", "rho", "cda_m2", "crr", "eta_drive", "p_ice_kw", "mc_n", "seed")
    }
    vehicle.update(
        mass_kg_range=list(cfg.mass_kg_range),
        cda_rel_range=list(cfg.cda_rel_range),
        p_ice_kw_range=list(cfg.p_ice_kw_range),
        eta_range=list(cfg.eta_range),
    )
    return MetaOut(
        version=__version__,
        disclaimer=DISCLAIMER,
        year=year,
        era=lim.name,
        limits=limits_dict(lim),
        vehicle=vehicle,
        notes=cfg.notes,
        model=model_constants(),
        states=STATES,
        sources=[
            "FastF1 (F1 live timing)",
            "TracingInsights archive (github.com/TracingInsights, Apache-2.0)",
        ],
        admin_token_required=admin_token() is not None,
    )
