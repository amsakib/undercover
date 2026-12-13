"""Signing in: the handler behind a Supabase Auth token.

The dashboard signs in with Supabase Auth and sends the session's access token.
The backend checks it against the project's public keys and finds the handler by
the token's email. `SignedIn` and `Approver` are the dependencies for the actions
a handler takes.

The agent's side sends UNDERCOVER_API_KEY in the X-API-Key header instead.
`AgentKey` guards what only the agent does, and `AgentOrHandler` what both do.
"""

import os
import secrets
from functools import cache
from typing import Annotated, Any

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select

from backend.db import DB
from backend.tables import handlers

AUDIENCE = "authenticated"
ALGORITHMS = ["ES256", "RS256"]
NOT_AN_APPROVER = "Only a handler who can sign off payouts over the limit can do this"

bearer = HTTPBearer()
optional_bearer = HTTPBearer(auto_error=False)
api_key = APIKeyHeader(name="X-API-Key", auto_error=False)


@cache
def jwks_client() -> jwt.PyJWKClient:
    """The client for the project's public keys, under VITE_SUPABASE_URL."""
    return jwt.PyJWKClient(
        f"{os.environ['VITE_SUPABASE_URL']}/auth/v1/.well-known/jwks.json"
    )


SignIn = Annotated[HTTPAuthorizationCredentials, Depends(bearer)]


def email_in(token: str) -> str:
    """The email in a valid token, or a 401."""
    try:
        key = jwks_client().get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=ALGORITHMS, audience=AUDIENCE)
    except jwt.PyJWTError as error:
        raise HTTPException(401, "Please sign in again") from error
    return claims["email"]


def signed_in(credentials: SignIn, conn: DB) -> dict[str, Any]:
    """The signed-in handler, or a 401."""
    email = email_in(credentials.credentials)
    handler = conn.scalar(select(handlers.c.data).where(handlers.c.email == email))
    if handler is None:
        raise HTTPException(401, f"{email} is not a claims handler")
    return handler


SignedIn = Annotated[dict[str, Any], Depends(signed_in)]


def approver(handler: SignedIn) -> dict[str, Any]:
    """A signed-in handler who can sign off payouts over the limit, or a 403."""
    if not handler["can_approve_over_limit"]:
        raise HTTPException(403, NOT_AN_APPROVER)
    return handler


Approver = Annotated[dict[str, Any], Depends(approver)]


def is_the_key(key: str | None) -> bool:
    """Whether a key is UNDERCOVER_API_KEY; with none set, no key is."""
    expected = os.getenv("UNDERCOVER_API_KEY")
    if not expected or not key:
        return False
    return secrets.compare_digest(key.encode(), expected.encode())


def agent_key(key: Annotated[str | None, Depends(api_key)]) -> None:
    """The agent's key, or a 401."""
    if not is_the_key(key):
        raise HTTPException(401, "A valid X-API-Key is needed")


def agent_or_handler(
    key: Annotated[str | None, Depends(api_key)],
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(optional_bearer)
    ],
    conn: DB,
) -> None:
    """The agent's key or a signed-in handler, or a 401."""
    if is_the_key(key):
        return
    if credentials is None:
        raise HTTPException(401, "Please sign in or send a valid X-API-Key")
    signed_in(credentials, conn)


AgentKey = Depends(agent_key)
AgentOrHandler = Depends(agent_or_handler)
Handler = Depends(signed_in)
