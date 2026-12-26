"""Automated tests for Module 6: Notifications, reminders, preferences, and isolation."""

from datetime import datetime, timedelta

import pytest

from app import create_app
from app.config import TestConfig
from app.extensions import db
from app.models.notification import Notification, NotificationSettings
from app.services.auth_service import register_user
from app.services.notification_service import (
    generate_deadline_reminders,
    get_or_create_settings,
    get_unread_count,
    get_user_notifications,
    update_notification_settings,
)
from app.services.task_service import create_task, delete_task

FIXED_NOW = datetime(2026, 12, 26, 15, 0, 0)


@pytest.fixture
def app():
    app = create_app(TestConfig)
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def _create_user(app, username="alice", email="alice@example.com", password="Password123"):
    with app.app_context():
        user, errors = register_user(username, email, password, password)
        assert user is not None and errors == []
        return user.id


def _login(client, email="alice@example.com", password="Password123"):
    res = client.post(
        "/login",
        data={"identifier": email, "password": password},
        follow_redirects=False,
    )
    assert res.status_code == 302


def _fmt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M")


# --- Auth Protection ---


def test_notification_and_settings_routes_require_login(client):
    for url in ("/notifications/", "/settings", "/notifications/api/poll", "/notifications/1/open"):
        res = client.get(url, follow_redirects=False)
        assert res.status_code == 302
        assert "/login" in res.headers["Location"]


# --- Scenarios 1, 2, 3, 13: Reminders, Completed Skip, No Duplicates ---


def test_upcoming_and_overdue_reminders_and_no_duplicates(app):
    user_id = _create_user(app)
    with app.app_context():
        # Upcoming within default 30 min window
        create_task(
            user_id,
            {
                "title": "Submit Lab",
                "deadline": _fmt(FIXED_NOW + timedelta(minutes=20)),
                "importance": "Low",
                "manual_priority_override": "High",
            },
        )
        # Too far away for 30 min window (2 hours out)
        create_task(
            user_id,
            {
                "title": "Later Task",
                "deadline": _fmt(FIXED_NOW + timedelta(hours=2)),
                "importance": "Medium",
            },
        )
        # Overdue task
        create_task(
            user_id,
            {
                "title": "Missed Report",
                "deadline": _fmt(FIXED_NOW - timedelta(minutes=45)),
                "importance": "High",
            },
        )
        # Completed overdue task -> must NOT generate reminder
        create_task(
            user_id,
            {
                "title": "Finished Old Task",
                "deadline": _fmt(FIXED_NOW - timedelta(days=1)),
                "status": "Completed",
            },
        )

        # First run creates exactly 2 reminders (Submit Lab + Missed Report)
        created_1 = generate_deadline_reminders(now=FIXED_NOW, user_id=user_id)
        assert created_1 == 2

        notifs = get_user_notifications(user_id)
        assert len(notifs) == 2
        titles = " ".join(n.title for n in notifs)
        assert "Submit Lab" in titles
        assert "Missed Report" in titles
        assert "Later Task" not in titles
        assert "Finished Old Task" not in titles
        # Respects manual priority override on Submit Lab
        assert "[High Priority]" in titles
        assert get_unread_count(user_id) == 2

        # Second run MUST create 0 duplicates
        created_2 = generate_deadline_reminders(now=FIXED_NOW, user_id=user_id)
        assert created_2 == 0
        assert len(get_user_notifications(user_id)) == 2


# --- Scenarios 4-8, 15: In-App Notification Lifecycle & Open Task ---


def test_in_app_notification_read_read_all_open_delete_and_refresh(client, app):
    user_id = _create_user(app)
    with app.app_context():
        task, _, _ = create_task(
            user_id,
            {"title": "Prepare Slides", "deadline": _fmt(FIXED_NOW + timedelta(minutes=15))},
        )
        task_id = task.id
        t2, _, _ = create_task(
            user_id,
            {"title": "Email Mentor", "deadline": _fmt(FIXED_NOW - timedelta(minutes=10))},
        )
        t2_id = t2.id
        generate_deadline_reminders(now=FIXED_NOW, user_id=user_id)
        notifs = get_user_notifications(user_id)
        n_slides = next(n for n in notifs if n.task_id == task_id)
        n_email = next(n for n in notifs if n.task_id == t2_id)
        slides_nid = n_slides.id
        email_nid = n_email.id

    _login(client)

    # Notification Center & header bell display both notifications
    res = client.get("/notifications/")
    assert res.status_code == 200
    assert b"Prepare Slides" in res.data
    assert b"Email Mentor" in res.data

    # Mark individual notification read
    res = client.post(f"/notifications/{slides_nid}/read", follow_redirects=True)
    assert res.status_code == 200
    with app.app_context():
        assert get_unread_count(user_id) == 1

    # Click notification -> marks read and navigates to owning task's edit page
    res = client.get(f"/notifications/{email_nid}/open", follow_redirects=False)
    assert res.status_code == 302
    assert f"/tasks/{t2_id}/edit" in res.headers["Location"]
    with app.app_context():
        assert get_unread_count(user_id) == 0

    # Refresh Notification Center -> history persists
    refresh = client.get("/notifications/")
    assert refresh.status_code == 200
    assert b"Prepare Slides" in refresh.data

    # Deleted linked task handled gracefully when opening notification
    with app.app_context():
        delete_task(db.session.get(type(task), t2_id))
    res_deleted = client.get(f"/notifications/{email_nid}/open", follow_redirects=True)
    assert b"no longer exists" in res_deleted.data

    # Delete notification
    res_del = client.post(f"/notifications/{slides_nid}/delete", follow_redirects=True)
    assert res_del.status_code == 200
    assert b"Prepare Slides" not in res_del.data

    # Mark all as read when another unread notification exists
    with app.app_context():
        create_task(
            user_id,
            {"title": "New Urgent", "deadline": _fmt(FIXED_NOW - timedelta(minutes=5))},
        )
        generate_deadline_reminders(now=FIXED_NOW, user_id=user_id)
        assert get_unread_count(user_id) >= 1

    client.post("/notifications/read-all", follow_redirects=True)
    with app.app_context():
        assert get_unread_count(user_id) == 0


# --- Scenarios 9-12: Preferences & Polling API ---


def test_settings_save_and_affect_reminder_generation_and_poll_api(client, app):
    user_id = _create_user(app)
    _login(client)

    # Save custom preferences: 2 hours window, desktop ON, overdue OFF
    res = client.post(
        "/settings",
        data={
            "in_app_enabled": "on",
            "desktop_enabled": "on",
            "upcoming_deadline_enabled": "on",
            "reminder_minutes_before": "120",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Notification preferences saved." in res.data

    with app.app_context():
        settings = get_or_create_settings(user_id)
        assert settings.in_app_enabled is True
        assert settings.desktop_enabled is True
        assert settings.upcoming_deadline_enabled is True
        assert settings.overdue_reminder_enabled is False
        assert settings.reminder_minutes_before == 120

        # Task 90 min away NOW qualifies (because reminder window is 120 min)
        create_task(user_id, {"title": "Due in 90m", "deadline": _fmt(FIXED_NOW + timedelta(minutes=90))})
        # Overdue task must NOT notify because overdue_reminder_enabled is False
        create_task(user_id, {"title": "Skipped Overdue", "deadline": _fmt(FIXED_NOW - timedelta(minutes=10))})

        assert generate_deadline_reminders(now=FIXED_NOW, user_id=user_id) == 1

    # Poll API exposes unread count and desktop candidates when desktop_enabled is True
    poll = client.get("/notifications/api/poll")
    assert poll.status_code == 200
    data = poll.get_json()
    assert data["unread_count"] == 1
    assert data["desktop_enabled"] is True
    assert len(data["desktop_candidates"]) == 1
    assert "Due in 90m" in data["desktop_candidates"][0]["title"]

    # Disable both in-app and desktop -> no new reminders created & empty desktop list
    client.post(
        "/settings",
        data={"reminder_minutes_before": "30"},
        follow_redirects=True,
    )
    poll_off = client.get("/notifications/api/poll").get_json()
    assert poll_off["in_app_enabled"] is False
    assert poll_off["desktop_enabled"] is False
    assert poll_off["desktop_candidates"] == []

    with app.app_context():
        create_task(user_id, {"title": "Silenced Task", "deadline": _fmt(FIXED_NOW + timedelta(minutes=5))})
        assert generate_deadline_reminders(now=FIXED_NOW, user_id=user_id) == 0


def test_invalid_reminder_interval_rejected(app):
    user_id = _create_user(app)
    with app.app_context():
        settings, error = update_notification_settings(
            user_id,
            in_app_enabled=True,
            desktop_enabled=False,
            upcoming_deadline_enabled=True,
            overdue_reminder_enabled=True,
            raw_minutes="999",
        )
        assert settings is None and error is not None


# --- Scenario 14: Two Users Isolated ---


def test_two_users_have_completely_separate_notifications(client, app):
    alice_id = _create_user(app, username="alice", email="alice@example.com")
    bob_id = _create_user(app, username="bob", email="bob@example.com")

    with app.app_context():
        create_task(alice_id, {"title": "Alice Deadline", "deadline": _fmt(FIXED_NOW + timedelta(minutes=10))})
        create_task(bob_id, {"title": "Bob Deadline", "deadline": _fmt(FIXED_NOW + timedelta(minutes=10))})
        generate_deadline_reminders(now=FIXED_NOW)
        alice_notif_id = get_user_notifications(alice_id)[0].id

    _login(client, email="bob@example.com")

    bob_center = client.get("/notifications/")
    assert b"Bob Deadline" in bob_center.data
    assert b"Alice Deadline" not in bob_center.data

    # Bob cannot open, read, or delete Alice's notification
    assert client.get(f"/notifications/{alice_notif_id}/open").status_code == 404
    assert client.post(f"/notifications/{alice_notif_id}/read").status_code == 404
    assert client.post(f"/notifications/{alice_notif_id}/delete").status_code == 404

    with app.app_context():
        assert db.session.get(Notification, alice_notif_id).is_read is False
        assert db.session.query(NotificationSettings).filter_by(user_id=alice_id).count() == 1
        assert db.session.query(NotificationSettings).filter_by(user_id=bob_id).count() == 1
