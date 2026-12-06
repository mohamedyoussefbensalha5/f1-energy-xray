"""ASGI entry point for uvicorn: ``uvicorn app.asgi:app --app-dir backend``."""

from app.main import create_app

app = create_app()
