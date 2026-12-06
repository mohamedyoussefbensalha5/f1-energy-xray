"""Analyses: create (runs in the background), list, read, trace, delete."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.models import Analysis, LapResult
from app.schemas import AnalysisCreate, AnalysisOut, AnalysisSummary, LapTrace
from app.security import require_operator
from app.services import analysis_headline, limits_dict, run_analysis
from xray.constants import limits_for_year

DbSession = Annotated[Session, Depends(get_db)]

router = APIRouter(prefix="/api/analyses", tags=["analyses"])


def _get(db: Session, analysis_id: int) -> Analysis:
    a = db.scalar(
        select(Analysis).options(selectinload(Analysis.laps)).where(Analysis.id == analysis_id)
    )
    if a is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Analysis {analysis_id} not found.")
    return a


def _normalise_drivers(spec: str) -> str:
    return spec.lower() if spec.lower().startswith("top") else spec.upper()


def _out(a: Analysis) -> AnalysisOut:
    out = AnalysisOut.model_validate(a)
    out.headline = analysis_headline(a)
    return out


@router.get("", response_model=list[AnalysisSummary])
def list_analyses(db: DbSession) -> list[Analysis]:
    """All analyses, newest first."""
    return list(db.scalars(select(Analysis).order_by(Analysis.id.desc())))


@router.post(
    "",
    response_model=AnalysisOut,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_operator)],
)
def create_analysis(req: AnalysisCreate, background: BackgroundTasks, db: DbSession) -> AnalysisOut:
    """Queue an analysis; poll ``GET /api/analyses/{id}`` until ``status`` is done/failed."""
    a = Analysis(
        year=req.year,
        gp="Synthetic" if req.synthetic else req.gp,
        session=req.session,
        drivers=req.drivers.lower()
        if req.drivers.lower().startswith("top")
        else req.drivers.upper(),
        source_requested="synthetic" if req.synthetic else req.source,
        synthetic=req.synthetic,
        status="queued",
        progress="Queued.",
        params={
            "overrides": req.overrides.as_dict() if req.overrides else {},
            "monte_carlo": req.monte_carlo,
            "adaptive": req.adaptive,
        },
    )
    db.add(a)
    db.commit()
    background.add_task(run_analysis, a.id)
    return _out(_get(db, a.id))


@router.get("/{analysis_id}", response_model=AnalysisOut)
def get_analysis(analysis_id: int, db: DbSession) -> AnalysisOut:
    """Status, parameters, per-driver KPIs, warnings and notes."""
    return _out(_get(db, analysis_id))


@router.get("/{analysis_id}/laps/{driver}", response_model=LapTrace)
def get_trace(analysis_id: int, driver: str, db: DbSession) -> LapTrace:
    """10 Hz arrays of one lap (distance, speed, power with band, state, pedals, X/Y)."""
    a = _get(db, analysis_id)
    lap = db.scalar(
        select(LapResult).where(
            LapResult.analysis_id == analysis_id, LapResult.driver == driver.upper()
        )
    )
    if lap is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No lap for {driver} in {analysis_id}.")
    return LapTrace(
        driver=lap.driver,
        context=a.context,
        synthetic=a.synthetic,
        limits=limits_dict(limits_for_year(a.year)),
        columns=lap.trace,
    )


@router.delete(
    "/{analysis_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_operator)],
)
def delete_analysis(analysis_id: int, db: DbSession) -> None:
    """Delete an analysis and its laps."""
    a = _get(db, analysis_id)
    if a.status == "running":
        raise HTTPException(status.HTTP_409_CONFLICT, "Analysis is running.")
    db.delete(a)
    db.commit()
