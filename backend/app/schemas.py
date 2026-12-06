"""Pydantic schemas: the API contract."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Status = Literal["queued", "running", "done", "failed"]

DRIVERS_PATTERN = r"^(top([1-9]|1\d|2[0-2])|[A-Za-z]{3}(,[A-Za-z]{3}){0,21})$"
"""``topN`` (N <= 22) or up to 22 comma-separated three-letter abbreviations."""


class VehicleOverrides(BaseModel):
    """Optional replacements of the nominal vehicle assumptions (physical ranges enforced)."""

    model_config = ConfigDict(extra="forbid")

    mass_kg: float | None = Field(None, ge=700, le=900, description="Car mass [kg]")
    cda_m2: float | None = Field(None, ge=0.5, le=1.6, description="Drag area [m^2]")
    p_ice_kw: float | None = Field(None, ge=250, le=700, description="ICE power [kW]")
    eta_drive: float | None = Field(None, ge=0.80, le=0.97, description="Driveline efficiency")

    def as_dict(self) -> dict[str, float]:
        """Only the fields that were set."""
        return {k: v for k, v in self.model_dump().items() if v is not None}


class AnalysisCreate(BaseModel):
    """Request to analyse a session."""

    model_config = ConfigDict(extra="forbid")

    year: int = Field(2026, ge=2018, le=2030)
    gp: str = Field("Monza", min_length=2, max_length=60)
    session: str = Field("Q", pattern=r"^(Q|R|S|SQ|FP1|FP2|FP3)$")
    drivers: str = Field("top4", pattern=DRIVERS_PATTERN)
    source: Literal["auto", "fastf1", "tracinginsights"] = "auto"
    synthetic: bool = False
    monte_carlo: bool = True
    adaptive: bool = False
    overrides: VehicleOverrides | None = None


class LapSummary(BaseModel):
    """One driver's KPIs (no trace)."""

    model_config = ConfigDict(from_attributes=True)

    rank: int
    driver: str
    team: str
    lap_number: int | None
    lap_time_s: float | None
    fastest_lap_number: int | None
    fastest_lap_time_s: float | None
    clean_air: bool | None
    lap_description: str
    kpis: dict[str, Any]
    warnings: list[str]
    notes: list[str]
    cut_points_m: list[float]
    elapsed_s: float


class AnalysisSummary(BaseModel):
    """Analysis row for lists."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    finished_at: datetime | None
    year: int
    gp: str
    session: str
    drivers: str
    source_requested: str
    synthetic: bool
    status: Status
    progress: str
    source_used: str | None
    context: str | None
    error: str | None


class AnalysisOut(AnalysisSummary):
    """Full analysis with parameters, lap KPIs and the draft headline."""

    params: dict[str, Any]
    laps: list[LapSummary]
    headline: str | None = None


class LapTrace(BaseModel):
    """Per-sample arrays of one lap (10 Hz); NaN is encoded as null."""

    driver: str
    context: str | None
    synthetic: bool
    limits: dict[str, float]
    columns: dict[str, list[Any]]


class SensitivityRequest(BaseModel):
    """Operating point and optional overrides for the tornado chart."""

    model_config = ConfigDict(extra="forbid")

    year: int = Field(2026, ge=2018, le=2030)
    v_kmh: float = Field(300.0, ge=50, le=380)
    a: float = Field(2.0, ge=-5, le=15)
    overrides: VehicleOverrides | None = None


class SensitivityRow(BaseModel):
    """One bar of the tornado chart."""

    parameter: str
    low: float
    high: float
    dp_low_kw: float
    dp_high_kw: float
    span_kw: float


class SensitivityOut(BaseModel):
    """Tornado data and the nominal P_K at the operating point."""

    v_kmh: float
    a: float
    p_nominal_kw: float
    rows: list[SensitivityRow]


class ValidationCheck(BaseModel):
    """One known-truth validation criterion."""

    id: str
    spec: str
    label: str
    truth: str
    estimate: str
    criterion: str
    passed: bool
    known_limitation: bool = False


class ValidationOut(BaseModel):
    """Live known-truth validation on the synthetic lap."""

    checks: list[ValidationCheck]
    passed: int
    total: int
    columns: dict[str, list[Any]]
    phases: dict[str, list[float]]


class MetaOut(BaseModel):
    """Regulation limits, vehicle assumptions and display metadata."""

    version: str
    disclaimer: str
    year: int
    era: str
    limits: dict[str, float]
    vehicle: dict[str, Any]
    notes: dict[str, str]
    model: dict[str, float]
    states: dict[str, dict[str, str]]
    sources: list[str]
    admin_token_required: bool
