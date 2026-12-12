"""Signed expiring session token authentication and per-owner document isolation."""

from __future__ import annotations

import hashlib
import hmac
import time
import uuid
from typing import Optional

from fastapi import Header, HTTPException, status

from app.config import get_settings


def _sign(payload: str) -> str:
    secret = get_settings().app_secret_key.encode("utf-8")
    return hmac.new(secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def issue_session_token(
    owner_id: Optional[str] = None,
    ttl_hours: Optional[int] = None,
) -> tuple[str, str]:
    """Create a signed expiring anonymous/citizen session token bound to an owner_id."""
    settings = get_settings()
    oid = owner_id or f"usr_{uuid.uuid4().hex[:16]}"
    ttl = settings.session_token_ttl_hours if ttl_hours is None else ttl_hours
    expires_at = int(time.time()) + int(ttl * 3600)
    payload = f"{oid}.{expires_at}"
    sig = _sign(payload)
    return oid, f"{payload}.{sig}"


def verify_session_token(token: str) -> str:
    """Verify an expiring X-Session-Token and return its owner_id or raise HTTP 401."""
    if not token or token.count(".") != 2:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid session token. Obtain a session from POST /api/v1/auth/session.",
        )
    owner_id, exp_str, sig = token.split(".", 2)
    if not owner_id or not exp_str.lstrip("-").isdigit():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed session token.",
        )

    payload = f"{owner_id}.{exp_str}"
    expected = _sign(payload)
    if not hmac.compare_digest(sig, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or tampered session token.",
        )

    if int(exp_str) < int(time.time()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session token has expired. Obtain a fresh session from POST /api/v1/auth/session.",
        )
    return owner_id


async def get_current_owner(x_session_token: Optional[str] = Header(default=None)) -> str:
    if not x_session_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="X-Session-Token header is required to access user documents.",
        )
    return verify_session_token(x_session_token)
