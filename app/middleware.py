"""HTTP middleware for the SAR application."""
from __future__ import annotations
from fastapi import Request
from fastapi.responses import JSONResponse
from .config import API_KEY


PROTECTED_PREFIXES = ("/api/",)
PUBLIC_PATHS = {"/api/health"}


async def api_key_middleware(request: Request, call_next):
    """
    If SAR_API_KEY is set in the environment, require all /api/* requests
    to include `X-API-Key: <key>`. When unset, the middleware is a no-op.
    """
    if not API_KEY:
        return await call_next(request)

    path = request.url.path
    if path in PUBLIC_PATHS or not any(path.startswith(p) for p in PROTECTED_PREFIXES):
        return await call_next(request)

    provided = request.headers.get("x-api-key", "")
    if provided != API_KEY:
        return JSONResponse(
            status_code=401,
            content={"detail": "Missing or invalid X-API-Key header."},
        )

    return await call_next(request)
