"""Signing in: the handler behind a Supabase Auth token.

The dashboard signs in with Supabase Auth and sends the session's access token.
The backend checks it against the project's public keys and finds the handler by
the token's email. `SignedIn` and `Approver` are the dependencies for the actions
a handler takes.
"""

import os
from functools import cache
from typing import Annotated, Any

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select

from backend.db import DB
from backend.tables import handlers

AUDIENCE = "authenticated"
ALGORITHMS = ["ES256", "RS256"]
NOT_AN_APPROVER = "Only a handler who can sign off payouts over the limit can do this"

bearer = HTTPBearer()


@cache
def jwks_client() -> jwt.PyJWKClient:
    """The client for the project's public keys, under VITE_SUPABASE_URL."""
    return jwt.PyJWKClient(
        f"{os.environ['VITE_SUPABASE_URL']}/auth/v1/.well-known/jwks.json"
    )


def email_in(token: str) -> str:
    """The email in a valid token, or a 401."""
    try:
        key = jwks_client().get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=ALGORITHMS, audience=AUDIENCE)
    except jwt.PyJWTError as error:
        raise HTTPException(401, "Please sign in again") from error
    return claims["email"]


def signed_in(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer)], conn: DB
) -> dict[str, Any]:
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
