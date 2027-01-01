"""Per-session localhost authentication token and strict CORS rules."""

from __future__ import annotations

import hmac
import os
import secrets

from fastapi import Header, HTTPException, Query, Request, status

_RUNTIME_TOKEN: str | None = None


def init_session_token() -> str:
    """Return configured WOODNEST_SESSION_TOKEN or generate a fresh per-session token."""
    global _RUNTIME_TOKEN
    env_tok = os.environ.get("WOODNEST_SESSION_TOKEN", "").strip()
    if env_tok:
        _RUNTIME_TOKEN = env_tok
    elif _RUNTIME_TOKEN is None:
        _RUNTIME_TOKEN = secrets.token_urlsafe(32)
    return _RUNTIME_TOKEN


def get_active_token(request: Request) -> str:
    env_tok = os.environ.get("WOODNEST_SESSION_TOKEN", "").strip()
    if env_tok:
        return env_tok
    tok = getattr(request.app.state, "session_token", None)
    if tok:
        return str(tok)
    return init_session_token()


def require_session_token(
    request: Request,
    x_woodnest_token: str | None = Header(default=None, alias="X-WoodNest-Token"),
    token: str | None = Query(default=None),
) -> None:
    """Enforce per-session auth token on protected API endpoints."""
    expected = get_active_token(request)
    provided = x_woodnest_token or token
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing WoodNest session token (X-WoodNest-Token).",
        )
