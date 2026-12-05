"""A stand-in for Supabase Auth for the end-to-end tests, on port 8004.

It signs tokens with a key of its own for the three handlers' emails and the one
password in HANDLER_PASSWORD, serves its public keys, and answers the browser's
cross-origin checks.
"""

import json
import os
import time
from pathlib import Path
from typing import Any

import jwt
import uvicorn
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Header, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
KEY_ID = "e2e"
HANDLERS = Path(__file__).parent.parent / "data" / "handlers.json"
EMAILS = [h["email"] for h in json.loads(HANDLERS.read_text())]
PASSWORD = os.environ["HANDLER_PASSWORD"]
LIFETIME = 3600

app = FastAPI(title="Supabase Auth stand-in")
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)


class PasswordGrant(BaseModel):
    email: str
    password: str


def user(email: str) -> dict[str, Any]:
    return {
        "id": email,
        "aud": "authenticated",
        "role": "authenticated",
        "email": email,
        "app_metadata": {},
        "user_metadata": {},
        "created_at": "2026-12-01T00:00:00Z",
    }


@app.get("/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the stand-in is running."""
    return {"status": "ok"}


@app.post("/auth/v1/token", operation_id="sign_in")
def sign_in(grant: PasswordGrant) -> dict[str, Any]:
    """Sign a handler in with their email and the one password."""
    if grant.email not in EMAILS or grant.password != PASSWORD:
        raise HTTPException(400, "Invalid login credentials")
    expires_at = int(time.time()) + LIFETIME
    claims = {"email": grant.email, "aud": "authenticated", "exp": expires_at}
    token = jwt.encode(claims, KEY, algorithm="RS256", headers={"kid": KEY_ID})
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": LIFETIME,
        "expires_at": expires_at,
        "refresh_token": f"refresh-{grant.email}",
        "user": user(grant.email),
    }


@app.get("/auth/v1/user", operation_id="get_user")
def get_user(authorization: str = Header()) -> dict[str, Any]:
    """The user behind a token."""
    token = authorization.removeprefix("Bearer ")
    return user(jwt.decode(token, options={"verify_signature": False})["email"])


@app.post("/auth/v1/logout", status_code=204, operation_id="sign_out")
def sign_out() -> Response:
    """Sign out."""
    return Response(status_code=204)


@app.get("/auth/v1/.well-known/jwks.json", operation_id="get_keys")
def get_keys() -> dict[str, Any]:
    """The public key the tokens are signed with."""
    key = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key()))
    return {"keys": [{**key, "kid": KEY_ID, "alg": "RS256", "use": "sig"}]}


uvicorn.run(app, port=8004)
