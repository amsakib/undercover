"""Supabase Auth tokens for the tests, signed with a key of the tests' own."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
DANA = "dana.whitfield@undercover.example"
MARCUS = "marcus.oyelaran@undercover.example"
AGENT_KEY = "test-agent-key-of-at-least-32-characters"


def token(email=DANA, audience="authenticated", expires_in=3600, key=KEY):
    claims = {
        "email": email,
        "aud": audience,
        "exp": datetime.now(UTC) + timedelta(seconds=expires_in),
    }
    return jwt.encode(claims, key, algorithm="RS256")


def headers(email=DANA):
    return {"Authorization": f"Bearer {token(email)}"}


def agent_headers(key=AGENT_KEY):
    return {"X-API-Key": key}


class Keys:
    """Stands in for the project's public keys."""

    def get_signing_key_from_jwt(self, token):
        jwt.get_unverified_header(token)
        return SimpleNamespace(key=KEY.public_key())
