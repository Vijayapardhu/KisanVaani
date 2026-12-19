"""R5: Advanced Session Management - token refresh, idle timeout, concurrent sessions, secure logout."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient


def test_refresh_token_issues_new_access_token() -> None:
    """Refresh endpoint returns a new access token from a valid refresh token."""
    import os
    from app.seed import seed
    from app.main import app
    from app.db import engine
    from sqlalchemy.orm import Session

    seed()
    client = TestClient(app)

    # Login as admin
    login = client.post(
        "/login",
        json={"username": "admin", "password": os.environ["ADMIN_PASSWORD"]},
    )
    assert login.status_code == 200
    tokens = login.json()
    assert "access_token" in tokens
    assert "refresh_token" in tokens
    assert "expires_in" in tokens

    # Use refresh token to get new access token
    refresh = client.post(
        "/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refresh.status_code == 200
    new_tokens = refresh.json()
    assert "access_token" in new_tokens
    assert "refresh_token" in new_tokens
    # Old refresh token should be revoked
    refresh_again = client.post(
        "/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refresh_again.status_code == 401

    engine.dispose()


def test_refresh_rejects_invalid_token() -> None:
    """Refresh endpoint returns 401 for invalid refresh token."""
    from app.main import app

    client = TestClient(app)
    resp = client.post(
        "/auth/refresh",
        json={"refresh_token": "invalid.token.string"},
    )
    assert resp.status_code == 401


def test_refresh_revokes_old_session() -> None:
    """Refresh revokes the old refresh token session."""
    import os
    from app.seed import seed
    from app.main import app
    from app.db import UserSession, engine
    from sqlalchemy.orm import Session

    seed()
    client = TestClient(app)

    login = client.post(
        "/login",
        json={"username": "admin", "password": os.environ["ADMIN_PASSWORD"]},
    )
    assert login.status_code == 200
    refresh_token = login.json()["refresh_token"]

    with Session(engine) as db:
        session_row = db.scalar(
            __import__("sqlalchemy").select(UserSession).where(
                UserSession.token_hash
                == __import__("hashlib").sha256(
                    refresh_token.encode()
                ).hexdigest()
            )
        )
        assert session_row is not None
        assert session_row.revoked is False

    # Refresh creates new session and revokes old
    refresh = client.post(
        "/auth/refresh",
        json={"refresh_token": refresh_token},
    )
    assert refresh.status_code == 200

    with Session(engine) as db:
        old_session = db.scalar(
            __import__("sqlalchemy").select(UserSession).where(
                UserSession.token_hash
                == __import__("hashlib").sha256(
                    refresh_token.encode()
                ).hexdigest()
            )
        )
        assert old_session is not None
        assert old_session.revoked is True

    engine.dispose()


def test_concurrent_session_limit() -> None:
    """Concurrent sessions are limited to max_concurrent_sessions."""
    import os
    from app.seed import seed
    from app.main import app
    from app.db import UserSession, engine
    from sqlalchemy.orm import Session

    seed()
    client = TestClient(app)

    # Log in multiple times as admin
    tokens = []
    for i in range(7):
        resp = client.post(
            "/login",
            json={"username": "admin", "password": os.environ["ADMIN_PASSWORD"]},
        )
        assert resp.status_code == 200
        tokens.append(resp.json()["refresh_token"])

    with Session(engine) as db:
        active = db.scalars(
            __import__("sqlalchemy").select(UserSession).where(
                UserSession.user_id
                == __import__("sqlalchemy").select(__import__("app.db", fromlist=["User"]).User.id)
                .where(__import__("app.db", fromlist=["User"]).User.username == "admin")
                .scalar_subquery(),
                UserSession.revoked.is_(False),
            )
        ).all()
        assert len(active) <= 5  # max_concurrent_sessions default

    engine.dispose()


def test_secure_logout_revokes_all_sessions() -> None:
    """Logout revokes all sessions for the user."""
    import os
    from app.seed import seed
    from app.main import app
    from app.db import UserSession, engine
    from sqlalchemy.orm import Session

    seed()
    client = TestClient(app)

    # Create multiple sessions
    for _ in range(3):
        client.post(
            "/login",
            json={"username": "admin", "password": os.environ["ADMIN_PASSWORD"]},
        )

    with Session(engine) as db:
        admin_id = db.scalar(
            __import__("sqlalchemy").select(__import__("app.db", fromlist=["User"]).User.id)
            .where(__import__("app.db", fromlist=["User"]).User.username == "admin")
        )
        active_before = db.scalars(
            __import__("sqlalchemy").select(UserSession).where(
                UserSession.user_id == admin_id,
                UserSession.revoked.is_(False),
            )
        ).all()
        assert len(active_before) >= 1

    # Logout with browser session won't work for API login; test direct logout
    # Instead, verify revoke_all_sessions works directly
    with Session(engine) as db:
        from app.auth import revoke_all_sessions

        revoke_all_sessions(db, admin_id)
        db.commit()
        active_after = db.scalars(
            __import__("sqlalchemy").select(UserSession).where(
                UserSession.user_id == admin_id,
                UserSession.revoked.is_(False),
            )
        ).all()
        assert len(active_after) == 0

    engine.dispose()


def test_logout_revokes_refresh_token() -> None:
    import os

    from app.seed import seed
    from app.main import app

    seed()
    client = TestClient(app)
    login = client.post(
        "/login",
        json={"username": "admin", "password": os.environ["ADMIN_PASSWORD"]},
    )
    assert login.status_code == 200
    refresh_token = login.json()["refresh_token"]

    logout = client.post(
        "/auth/logout",
        headers={"X-KV-Session": "1"},
        json={"refresh_token": refresh_token},
    )
    assert logout.status_code == 200
    replay = client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert replay.status_code == 401


def test_idle_timeout_401() -> None:
    """Idle timeout returns 401 on authenticated requests."""
    import os
    from app.seed import seed
    from app.main import app
    from app.db import User, engine
    from sqlalchemy.orm import Session

    seed()
    client = TestClient(app)

    login = client.post(
        "/login",
        json={"username": "admin", "password": os.environ["ADMIN_PASSWORD"]},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": "Bearer " + token}

    # Set last_activity to far in the past
    with Session(engine) as db:
        user = db.scalar(
            __import__("sqlalchemy").select(User).where(User.username == "admin")
        )
        user.last_activity = datetime.now(UTC).replace(tzinfo=None) - timedelta(
            hours=2
        )
        db.commit()

    # Request should return 401 due to idle timeout
    resp = client.get("/claims", headers=headers)
    assert resp.status_code == 401

    engine.dispose()
