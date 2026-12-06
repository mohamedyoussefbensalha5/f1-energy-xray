"""FastAPI application factory.

Run locally::

    uvicorn app.asgi:app --app-dir backend --reload

If ``frontend/dist`` exists (``npm run build``), the API also serves the web app, so a
single process runs the whole system.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from app import db
from app.models import Analysis
from app.routers import analyses, engineering, meta
from xray import DISCLAIMER, __version__

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def _startup(seed: bool) -> None:
    db.Base.metadata.create_all(db.engine())
    with db.new_session() as s:
        for a in s.scalars(select(Analysis).where(Analysis.status.in_(("queued", "running")))):
            a.status, a.error = "failed", "Interrupted by a server restart."
        s.commit()
        empty = s.scalar(select(Analysis.id).limit(1)) is None
    if seed and empty:  # offline demo content, always available
        from app.services import run_analysis

        with db.new_session() as s:
            a = Analysis(
                year=2026,
                gp="Synthetic",
                session="Q",
                drivers="top4",
                source_requested="synthetic",
                synthetic=True,
                progress="Queued.",
                params={"overrides": {}, "monte_carlo": True, "adaptive": False},
            )
            s.add(a)
            s.commit()
            new_id = a.id
        run_analysis(new_id)


def create_app(database_url: str | None = None, seed: bool | None = None) -> FastAPI:
    """Build the application (separate factory so tests use their own database)."""
    logging.basicConfig(level=logging.INFO)
    db.init_engine(database_url)
    if seed is None:
        seed = os.environ.get("XRAY_SEED_DEMO", "1") != "0"
    app = FastAPI(
        title="F1 Energy X-Ray API",
        version=__version__,
        description="Estimates of 2026 F1 MGU-K deployment and harvesting from "
        f"public telemetry. {DISCLAIMER}",
    )
    origins = [o.strip() for o in os.environ.get("XRAY_CORS_ORIGINS", "*").split(",") if o]
    app.add_middleware(
        CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"]
    )
    app.include_router(meta.router)
    app.include_router(analyses.router)
    app.include_router(engineering.router)
    _startup(seed)

    if FRONTEND_DIST.is_dir():
        app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            """Serve the single-page app (client-side routing)."""
            f = FRONTEND_DIST / path
            if path and f.is_file() and FRONTEND_DIST in f.resolve().parents:
                return FileResponse(f)
            return FileResponse(FRONTEND_DIST / "index.html")

    return app
