"""Automated tests for Module 1: User model and authentication flow."""

import pytest

from app import create_app
from app.config import TestConfig
from app.extensions import db
from app.models.user import User
from app.services.auth_service import authenticate_user, register_user


@pytest.fixture
def app():
    """Create a fresh Flask app with an isolated in-memory SQLite database."""
    app = create_app(TestConfig)
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    """Return a Flask test client for making HTTP requests."""
    return app.test_client()


def test_password_is_hashed_never_plain_text(app):
    with app.app_context():
        user = User(username="alice", email="alice@example.com")
        user.set_password("StrongPass123")
        db.session.add(user)
        db.session.commit()

        assert user.password_hash != "StrongPass123"
        assert user.check_password("StrongPass123") is True
        assert user.check_password("WrongPass123") is False


def test_register_service_validates_and_normalizes(app):
    with app.app_context():
        user, errors = register_user("Bob_1", "  BOB@Example.com ", "Secret123", "Secret123")
        assert errors == []
        assert user is not None
        assert user.username == "Bob_1"
        assert user.email == "bob@example.com"
        assert user.created_at is not None


def test_register_rejects_duplicate_username_or_email(app):
    with app.app_context():
        user, errors = register_user("carol", "carol@example.com", "Secret123", "Secret123")
        assert user is not None and errors == []

        dup_user, dup_errors = register_user("CAROL", "other@example.com", "Secret123", "Secret123")
        assert dup_user is None
        assert any("username" in err.lower() for err in dup_errors)

        dup_email, email_errors = register_user("carol2", "Carol@Example.com", "Secret123", "Secret123")
        assert dup_email is None
        assert any("email" in err.lower() for err in email_errors)


def test_register_rejects_invalid_inputs(app):
    with app.app_context():
        user, errors = register_user("ab", "not-an-email", "short", "mismatch")
        assert user is None
        assert len(errors) == 4


def test_authenticate_user_by_email_and_username(app):
    with app.app_context():
        register_user("dave", "dave@example.com", "Password99", "Password99")

        assert authenticate_user("dave@example.com", "Password99") is not None
        assert authenticate_user("DAVE", "Password99") is not None
        assert authenticate_user("dave", "WrongPassword") is None
        assert authenticate_user("nobody@example.com", "Password99") is None


def test_protected_dashboard_redirects_when_logged_out(client):
    response = client.get("/dashboard", follow_redirects=False)
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_full_register_logout_login_http_flow(client, app):
    # 1. Register via POST
    res = client.post(
        "/register",
        data={
            "username": "maya",
            "email": "maya@example.com",
            "password": "MyPassword1",
            "confirm_password": "MyPassword1",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Hello, maya" in res.data

    # 2. Verify user exists in database
    with app.app_context():
        saved = db.session.query(User).filter_by(email="maya@example.com").first()
        assert saved is not None

    # 3. Log out via POST
    res = client.post("/logout", follow_redirects=True)
    assert res.status_code == 200
    assert b"Welcome back" in res.data

    # 4. Dashboard is protected again
    res = client.get("/dashboard", follow_redirects=False)
    assert res.status_code == 302
    assert "/login" in res.headers["Location"]

    # 5. Wrong password fails
    res = client.post(
        "/login",
        data={"identifier": "maya@example.com", "password": "BadPassword"},
        follow_redirects=True,
    )
    assert b"Invalid email/username or password." in res.data

    # 6. Correct password logs back in
    res = client.post(
        "/login",
        data={"identifier": "maya@example.com", "password": "MyPassword1"},
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Hello, maya" in res.data


def test_open_redirect_is_blocked_on_login(client, app):
    with app.app_context():
        register_user("nina", "nina@example.com", "Password123", "Password123")

    res = client.post(
        "/login?next=https://evil.example.com",
        data={"identifier": "nina", "password": "Password123"},
        follow_redirects=False,
    )
    assert res.status_code == 302
    assert res.headers["Location"].endswith("/dashboard")
