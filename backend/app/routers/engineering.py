"""Engineering endpoints: live known-truth validation and sensitivity analysis."""

from __future__ import annotations

from fastapi import APIRouter

from app.schemas import SensitivityOut, SensitivityRequest, ValidationOut
from app.services import run_sensitivity, run_validation

router = APIRouter(prefix="/api", tags=["engineering"])


@router.get("/validation", response_model=ValidationOut)
def validation() -> dict:
    """Re-run the synthetic known-truth lap (TV-01) and grade every criterion."""
    return run_validation()


@router.post("/sensitivity", response_model=SensitivityOut)
def sensitivity(req: SensitivityRequest) -> dict:
    """One-at-a-time sensitivity of P_K (tornado data), optionally with overrides."""
    return run_sensitivity(
        req.year, req.v_kmh, req.a, req.overrides.as_dict() if req.overrides else None
    )
