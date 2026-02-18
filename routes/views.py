"""View routes for serving the SPA frontend."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import FileResponse

router = APIRouter(tags=["views"])


@router.get("/")
def index():
    """Serve the main SPA page."""
    return FileResponse("frontend/index.html")
