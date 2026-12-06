"""Optional write protection: read endpoints are public, writes need the admin token.

If ``XRAY_ADMIN_TOKEN`` is set, POST/DELETE requests must send it in ``X-Admin-Token``
(operator role); everyone else is a read-only visitor. Unset = open (local demo).
"""

from __future__ import annotations

import hmac
import os

from fastapi import Header, HTTPException, status


def admin_token() -> str | None:
    """Return the configured admin token, if any."""
    return os.environ.get("XRAY_ADMIN_TOKEN") or None


def require_operator(x_admin_token: str | None = Header(default=None)) -> None:
    """FastAPI dependency rejecting writes without the admin token (when one is set)."""
    expected = admin_token()
    if expected and not (x_admin_token and hmac.compare_digest(x_admin_token, expected)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Read-only visitor: admin token required.")
