"""ORM models: an analysis run and its per-driver lap results."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    """Timezone-aware current UTC time."""
    return datetime.now(UTC)


class Analysis(Base):
    """One request to analyse a session (or the synthetic demo)."""

    __tablename__ = "analyses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    year: Mapped[int] = mapped_column(Integer)
    gp: Mapped[str] = mapped_column(String(80))
    session: Mapped[str] = mapped_column(String(20))
    drivers: Mapped[str] = mapped_column(String(120))
    source_requested: Mapped[str] = mapped_column(String(20))
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(12), default="queued")
    progress: Mapped[str] = mapped_column(Text, default="")
    source_used: Mapped[str | None] = mapped_column(String(160))
    context: Mapped[str | None] = mapped_column(String(160))
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)

    laps: Mapped[list[LapResult]] = relationship(
        back_populates="analysis", cascade="all, delete-orphan", order_by="LapResult.rank"
    )


class LapResult(Base):
    """Energy X-Ray of one driver's lap within an analysis."""

    __tablename__ = "lap_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    analysis_id: Mapped[int] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"))
    rank: Mapped[int] = mapped_column(Integer)
    driver: Mapped[str] = mapped_column(String(8))
    team: Mapped[str] = mapped_column(String(60), default="")
    lap_number: Mapped[int | None] = mapped_column(Integer)
    lap_time_s: Mapped[float | None] = mapped_column(Float)
    fastest_lap_number: Mapped[int | None] = mapped_column(Integer)
    fastest_lap_time_s: Mapped[float | None] = mapped_column(Float)
    clean_air: Mapped[bool | None] = mapped_column(Boolean)
    lap_description: Mapped[str] = mapped_column(Text, default="")
    kpis: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list)
    notes: Mapped[list[str]] = mapped_column(JSON, default=list)
    cut_points_m: Mapped[list[float]] = mapped_column(JSON, default=list)
    elapsed_s: Mapped[float] = mapped_column(Float, default=0.0)
    trace: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    analysis: Mapped[Analysis] = relationship(back_populates="laps")
