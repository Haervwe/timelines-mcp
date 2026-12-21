"""
Tests for user identity resolution (JWT in HTTP mode, default in STDIO mode)
"""

from types import SimpleNamespace
from uuid import UUID, uuid4

import jwt
import pytest

from timelines_mcp import auth

DEFAULT_USER = UUID("00000000-0000-0000-0000-000000000001")


@pytest.fixture
def http_context(monkeypatch):
    """Patch fastmcp's request accessors; returns a setter for token and headers"""

    def set_context(access_token=None, headers=None):
        monkeypatch.setattr(auth, "get_access_token", lambda: access_token)
        monkeypatch.setattr(auth, "get_http_headers", lambda: headers or {})

    return set_context


def bearer(claims: dict) -> dict[str, str]:
    token = jwt.encode(claims, "secret-key-long-enough-for-hs256-tests", algorithm="HS256")
    return {"authorization": f"Bearer {token}"}


class TestVerifiedToken:
    def test_returns_sub_claim_as_uuid(self, http_context):
        user_id = uuid4()
        http_context(access_token=SimpleNamespace(claims={"sub": str(user_id)}))

        assert auth.get_user_id() == user_id

    @pytest.mark.parametrize("claims", [None, {}, {"email": "a@b.c"}])
    def test_missing_sub_claim_rejected(self, http_context, claims):
        http_context(access_token=SimpleNamespace(claims=claims))

        with pytest.raises(ValueError, match="missing 'sub' claim"):
            auth.get_user_id()

    @pytest.mark.parametrize("sub", ["not-a-uuid", 12345])
    def test_invalid_sub_format_rejected(self, http_context, sub):
        http_context(access_token=SimpleNamespace(claims={"sub": sub}))

        with pytest.raises(ValueError, match="Invalid user_id format"):
            auth.get_user_id()


class TestUnverifiedHttpRequest:
    def test_token_with_sub_reports_verification_failure(self, http_context):
        http_context(headers=bearer({"sub": str(uuid4())}))

        with pytest.raises(ValueError, match="JWT verification failed"):
            auth.get_user_id()

    def test_token_without_sub_reports_missing_claim(self, http_context):
        http_context(headers=bearer({"name": "anon"}))

        with pytest.raises(ValueError, match="missing 'sub' claim"):
            auth.get_user_id()

    def test_malformed_token_rejected(self, http_context):
        http_context(headers={"authorization": "Bearer not.a.jwt"})

        with pytest.raises(ValueError, match="Invalid JWT token format"):
            auth.get_user_id()

    @pytest.mark.parametrize(
        "headers",
        [{"authorization": "Basic dXNlcjpwYXNz"}, {"user-agent": "test"}],
    )
    def test_missing_bearer_token_rejected(self, http_context, headers):
        http_context(headers=headers)

        with pytest.raises(ValueError, match="Authentication required"):
            auth.get_user_id()


class TestStdioMode:
    def test_returns_default_single_user(self, http_context):
        http_context()

        assert auth.get_user_id() == DEFAULT_USER
