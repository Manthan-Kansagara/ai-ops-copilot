from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_admin, require_reviewer
from app.core.config import Settings
from app.core.security import hash_refresh_token
from app.models.refresh_token import RefreshToken
from app.models.user import User
from scripts.seed import DEMO_USERS


def test_register_creates_user_and_hides_password_hash(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "Alice.Smith@Example.com",
            "full_name": "  Alice Smith  ",
            "password": "StrongPassword123",
            "role": "admin",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "alice.smith@example.com"
    assert body["full_name"] == "Alice Smith"
    assert body["role"] == "user"
    assert body["is_active"] is True
    assert "password_hash" not in body
    assert "password" not in body


def test_register_duplicate_email_returns_409(
    client: TestClient,
    standard_user: User,
) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": standard_user.email.upper(),
            "full_name": "Duplicate User",
            "password": "StrongPassword123",
        },
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EMAIL_ALREADY_EXISTS"


def test_register_short_password_returns_422(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "short@example.com",
            "full_name": "Short Pass",
            "password": "short",
        },
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_login_returns_token_and_me_returns_current_user(
    client: TestClient,
    standard_user: User,
) -> None:
    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": standard_user.email, "password": "Password123!"},
    )

    assert login_response.status_code == 200
    token_body = login_response.json()
    assert token_body["token_type"] == "bearer"
    token = token_body["access_token"]

    me_response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_response.status_code == 200
    me_body = me_response.json()
    assert me_body["id"] == str(standard_user.id)
    assert me_body["email"] == standard_user.email
    assert me_body["role"] == "user"
    assert "password_hash" not in me_body


def test_login_with_wrong_password_returns_401(
    client: TestClient,
    standard_user: User,
) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": standard_user.email, "password": "WrongPassword!"},
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_me_without_token_returns_401(client: TestClient) -> None:
    response = client.get("/api/v1/auth/me")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "NOT_AUTHENTICATED"


def test_me_with_expired_token_returns_401(
    client: TestClient,
    standard_user: User,
    test_settings: Settings,
) -> None:
    expired_token = jwt.encode(
        {
            "sub": str(standard_user.id),
            "role": standard_user.role,
            "exp": datetime.now(UTC) - timedelta(minutes=5),
        },
        test_settings.jwt_secret,
        algorithm=test_settings.jwt_algorithm,
    )

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_TOKEN"


def test_refresh_rotates_token_and_reuse_revokes_family(
    client: TestClient,
    db_session: Session,
    standard_user: User,
    test_settings: Settings,
) -> None:
    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": standard_user.email, "password": "Password123!"},
    )
    assert login_response.status_code == 200
    first_cookie = login_response.cookies.get(test_settings.refresh_cookie_name)
    assert first_cookie is not None

    # First refresh succeeds and rotates to a new token.
    refresh_response = client.post("/api/v1/auth/refresh")
    assert refresh_response.status_code == 200
    assert "access_token" in refresh_response.json()
    second_cookie = refresh_response.cookies.get(test_settings.refresh_cookie_name)
    assert second_cookie is not None
    assert second_cookie != first_cookie

    # Replaying the revoked first cookie must fail and revoke the whole active family.
    client.cookies.set(test_settings.refresh_cookie_name, first_cookie)
    replay_response = client.post("/api/v1/auth/refresh")
    assert replay_response.status_code == 401
    assert replay_response.json()["error"]["code"] == "INVALID_REFRESH_TOKEN"

    second_row = db_session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(second_cookie))
    )
    assert second_row is not None
    assert second_row.revoked_at is not None


def test_logout_revokes_refresh_cookie(
    client: TestClient,
    db_session: Session,
    standard_user: User,
    test_settings: Settings,
) -> None:
    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": standard_user.email, "password": "Password123!"},
    )
    raw_cookie = login_response.cookies.get(test_settings.refresh_cookie_name)
    assert raw_cookie is not None

    logout_response = client.post("/api/v1/auth/logout")
    assert logout_response.status_code == 204

    token_row = db_session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw_cookie))
    )
    assert token_row is not None
    assert token_row.revoked_at is not None


def test_role_dependencies_enforce_reviewer_and_admin_access(
    client: TestClient,
    standard_user: User,
    reviewer_user: User,
    admin_user: User,
    auth_headers_for: Callable[[User], dict[str, str]],
) -> None:
    @client.app.get("/_test/reviewer")  # type: ignore[union-attr]
    def reviewer_probe(
        user: Annotated[User, Depends(require_reviewer)],
    ) -> dict[str, str]:
        return {"role": user.role}

    @client.app.get("/_test/admin")  # type: ignore[union-attr]
    def admin_probe(
        user: Annotated[User, Depends(require_admin)],
    ) -> dict[str, str]:
        return {"role": user.role}

    assert client.get("/_test/reviewer", headers=auth_headers_for(standard_user)).status_code == 403
    assert client.get("/_test/reviewer", headers=auth_headers_for(reviewer_user)).status_code == 200
    assert client.get("/_test/reviewer", headers=auth_headers_for(admin_user)).status_code == 200

    assert client.get("/_test/admin", headers=auth_headers_for(standard_user)).status_code == 403
    assert client.get("/_test/admin", headers=auth_headers_for(reviewer_user)).status_code == 403
    assert client.get("/_test/admin", headers=auth_headers_for(admin_user)).status_code == 200


def test_login_rate_limiter_returns_429_after_limit(
    client: TestClient,
    standard_user: User,
    test_settings: Settings,
) -> None:
    for _ in range(test_settings.auth_rate_limit_max_requests):
        res = client.post(
            "/api/v1/auth/login",
            json={"email": standard_user.email, "password": "WrongPassword!"},
        )
        assert res.status_code == 401

    limited = client.post(
        "/api/v1/auth/login",
        json={"email": standard_user.email, "password": "WrongPassword!"},
    )
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"


def test_seed_demo_users_defines_all_three_roles() -> None:
    roles = {spec.role.value for spec in DEMO_USERS}
    assert roles == {"user", "reviewer", "admin"}
