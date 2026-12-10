"""Authentication and session endpoints."""

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.auth import issue_session_token

router = APIRouter(prefix="/api/v1/auth", tags=["Auth"])


class SessionResponse(BaseModel):
    owner_id: str
    session_token: str
    token_header: str = "X-Session-Token"


@router.post("/session", response_model=SessionResponse)
async def create_session() -> SessionResponse:
    """Issue a signed citizen session token for private document isolation."""
    owner_id, token = issue_session_token()
    return SessionResponse(owner_id=owner_id, session_token=token)
