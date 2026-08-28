from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException

from backend.auth import JWTAuthenticator


class StaticJwks:
    def __init__(self, public_key):
        self._public_key = public_key

    def get_signing_key_from_jwt(self, _token):
        return SimpleNamespace(key=self._public_key)


def authenticator(public_key) -> JWTAuthenticator:
    instance = JWTAuthenticator.__new__(JWTAuthenticator)
    instance._issuer = "https://issuer.example"
    instance._audience = "authenticated"
    instance._algorithms = ("RS256",)
    instance._jwks = StaticJwks(public_key)
    return instance


@pytest.mark.asyncio
async def test_oidc_verification_checks_issuer_audience_and_subject():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    user_id = uuid4()
    token = jwt.encode(
        {
            "sub": str(user_id),
            "session_id": "auth-session",
            "iss": "https://issuer.example",
            "aud": "authenticated",
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        private_key,
        algorithm="RS256",
    )
    claims = await authenticator(private_key.public_key()).verify(token)
    assert claims.user_id == user_id
    assert claims.auth_session_id == "auth-session"


@pytest.mark.asyncio
async def test_oidc_rejects_wrong_audience():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": str(uuid4()),
            "iss": "https://issuer.example",
            "aud": "wrong",
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        private_key,
        algorithm="RS256",
    )
    with pytest.raises(HTTPException) as exc:
        await authenticator(private_key.public_key()).verify(token)
    assert exc.value.status_code == 401
