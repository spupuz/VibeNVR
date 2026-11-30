"""Tests for API token expiry enforcement in auth_service.

Regression + security coverage for the sentinel fix that makes expired API
tokens unusable on every authentication path, and that keeps the expiry
comparison safe when the database round-trips ``expires_at`` as an
offset-naive datetime (SQLite).
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

import auth_service
import models

PAST = datetime.now(timezone.utc) - timedelta(days=1)
FUTURE = datetime.now(timezone.utc) + timedelta(days=1)


def _make_token(expires_at, is_active=True):
    """Build an ApiToken row without touching a real database."""
    token = models.ApiToken(
        id=1,
        name="test",
        token_hash="hash",
        is_active=is_active,
        expires_at=expires_at,
    )
    token.created_by = models.User(
        id=1,
        username="tester",
        email="tester@example.com",
        role="admin",
        language="en",
        auth_source="local",
        oauth_subject_id=None,
        avatar_path=None,
        created_at=datetime.now(timezone.utc),
        is_2fa_enabled=False,
    )
    return token


# --- Functioning -----------------------------------------------------------

def test_naive_expiry_is_normalised_to_utc():
    """A naive expires_at (SQLite round-trip) must not raise."""
    naive_past = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=1)
    naive_future = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=1)

    assert auth_service._is_api_token_expired(_make_token(naive_past)) is True
    assert auth_service._is_api_token_expired(_make_token(naive_future)) is False


def test_aware_expiry_is_compared_against_utc_now():
    assert auth_service._is_api_token_expired(_make_token(PAST)) is True
    assert auth_service._is_api_token_expired(_make_token(FUTURE)) is False


def test_token_without_expiry_never_expires():
    assert auth_service._is_api_token_expired(_make_token(None)) is False


# --- Security: expired tokens must be rejected on every path ----------------

@pytest.mark.asyncio
async def test_verify_api_token_rejects_expired_token():
    db = MagicMock()
    with patch("crud.get_api_token_by_hash", return_value=_make_token(PAST)):
        with pytest.raises(HTTPException) as exc:
            await auth_service.verify_api_token(x_api_key="raw", db=db)

    assert exc.value.status_code == 401
    assert exc.value.detail == "API Key has expired"


@pytest.mark.asyncio
async def test_verify_api_token_optional_returns_none_for_expired_token():
    db = MagicMock()
    with patch("crud.get_api_token_by_hash", return_value=_make_token(PAST)):
        assert await auth_service.verify_api_token_optional(x_api_key="raw", db=db) is None


@pytest.mark.asyncio
async def test_verify_api_token_rejects_expired_token_with_naive_expires_at():
    """SQLite returns naive expires_at: must yield 401, never a 500 TypeError."""
    db = MagicMock()
    naive_past = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=1)
    with patch("crud.get_api_token_by_hash", return_value=_make_token(naive_past)):
        with pytest.raises(HTTPException) as exc:
            await auth_service.verify_api_token(x_api_key="raw", db=db)

    assert exc.value.status_code == 401
    assert exc.value.detail == "API Key has expired"


@pytest.mark.asyncio
async def test_verify_api_token_optional_handles_naive_expires_at():
    db = MagicMock()
    naive_past = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=1)
    with patch("crud.get_api_token_by_hash", return_value=_make_token(naive_past)):
        assert await auth_service.verify_api_token_optional(x_api_key="raw", db=db) is None


@pytest.mark.asyncio
async def test_get_current_user_rejects_expired_api_key():
    """The X-API-Key header path must not honour an expired token."""
    db = MagicMock()
    with patch("crud.get_api_token_by_hash", return_value=_make_token(PAST)):
        with pytest.raises(HTTPException) as exc:
            await auth_service.get_current_user(token=None, x_api_key="raw", db=db)

    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_get_current_user_from_query_rejects_expired_api_token():
    """The ?token= API-token fallback must not honour an expired token."""
    db = MagicMock()
    with patch("crud.get_api_token_by_hash", return_value=_make_token(PAST)):
        with pytest.raises(HTTPException) as exc:
            await auth_service.get_current_user_from_query(token="raw", db=db)

    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_inactive_token_still_rejected():
    db = MagicMock()
    with patch("crud.get_api_token_by_hash", return_value=_make_token(None, is_active=False)):
        with pytest.raises(HTTPException) as exc:
            await auth_service.verify_api_token(x_api_key="raw", db=db)

    assert exc.value.status_code == 401
    assert exc.value.detail == "Invalid or inactive API Key"


# --- Regression: valid tokens keep working ---------------------------------

@pytest.mark.asyncio
async def test_verify_api_token_accepts_unexpired_token():
    db = MagicMock()
    token = _make_token(FUTURE)
    with patch("crud.get_api_token_by_hash", return_value=token), \
            patch("crud.update_token_last_used"):
        assert await auth_service.verify_api_token(x_api_key="raw", db=db) is token


@pytest.mark.asyncio
async def test_verify_api_token_accepts_token_without_expiry():
    db = MagicMock()
    token = _make_token(None)
    with patch("crud.get_api_token_by_hash", return_value=token), \
            patch("crud.update_token_last_used"):
        assert await auth_service.verify_api_token(x_api_key="raw", db=db) is token


@pytest.mark.asyncio
async def test_get_current_user_accepts_unexpired_api_key():
    db = MagicMock()
    token = _make_token(FUTURE)
    with patch("crud.get_api_token_by_hash", return_value=token):
        user = await auth_service.get_current_user(token=None, x_api_key="raw", db=db)

    assert user.username == "tester"


@pytest.mark.asyncio
async def test_get_current_user_from_query_accepts_unexpired_api_token():
    db = MagicMock()
    token = _make_token(FUTURE)
    with patch("crud.get_api_token_by_hash", return_value=token):
        user = await auth_service.get_current_user_from_query(token="raw", db=db)

    assert user.username == "tester"
