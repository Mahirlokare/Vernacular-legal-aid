"""Signed session token authentication and per-owner document isolation."""

from __future__ import annotations

import hashlib
import hmac
import uuid
from typing import Optional

from fastapi import Header, HTTPException, status

from app.config import get_settings


def _sign(owner_id: str) -> str:
    secret = get_settings().app_secret_key.encode("utf-8")
    return hmac.new(secret, owner_id.encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def issue_session_token(owner_id: Optional[str] = None) -> tuple[str, str]:
    """Create a signed anonymous/citizen session token bound to an owner_id."""
    oid = owner_id or f"usr_{uuid.uuid4().hex[:16]}"
    sig = _sign(oid)
    return oid, f"{oid}.{sig}"


def verify_session_token(token: str) -> str:
    """Verify an X-Session-Token and return its owner_id or raise HTTP 401."""
    if not token or "." not in token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid session token. Obtain a session from POST /api/v1/auth/session.",
        )
    owner_id, sig = token.split(".", 1)
    expected = _sign(owner_id)
    if not hmac.compare_digest(sig, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or tampered session token.",
        )
    return owner_id


async def get_current_owner(x_session_token: Optional[str] = Header(default=None)) -> str:
    if not x_session_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="X-Session-Token header is required to access user documents.",
        )
    return verify_session_token(x_session_token)
