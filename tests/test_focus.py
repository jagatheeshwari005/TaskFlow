"""Automated tests for Module 5: Focus Mode, WorkSession timer, and isolation."""

from datetime import datetime, timedelta

import pytest

from app import create_app
from app.config import TestConfig
from app.extensions import db
from app.models.task import Task
from app.models.work_session import WorkSession, utc_now_naive
from app.services.auth_service import register_user
from app.services.focus_service import (
    cancel_focus_session,
    complete_focus_session,
    compute_elapsed_seconds,
    format_duration_hms,
    format_duration_human,
    get_session_history,
    get_task_focus_seconds_map,
    pause_focus_session,
    resume_focus_session,
    start_focus_session,
)
from app.services.task_service import create_task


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


def _logout(client):
    client.post("/logout", follow_redirects=False)


# --- Formatting Helpers ---


def test_duration_format_helpers():
    assert format_duration_hms(0) == "00:00:00"
    assert format_duration_hms(3665) == "01:01:05"
    assert format_duration_human(0) == "0s"
    assert format_duration_human(45) == "45s"
    assert format_duration_human(1510) == "25m 10s"
    assert format_duration_human(3600) == "1h"
    assert format_duration_human(4320) == "1h 12m"


# --- Auth Protection ---


def test_focus_routes_require_login(client):
    assert client.get("/focus/", follow_redirects=False).status_code == 302
    assert client.post("/focus/start", data={"task_id": "1"}, follow_redirects=False).status_code == 302
    for action in ("pause", "resume", "complete", "cancel"):
        res = client.post(f"/focus/1/{action}", follow_redirects=False)
        assert res.status_code == 302
        assert "/login" in res.headers["Location"]


# --- Scenarios 1-4, 8, 9: Multiple Pause/Resume Cycles Exclude Paused Time ---


def test_start_pause_resume_complete_excludes_paused_time(app):
    user_id = _create_user(app)
    t0 = datetime(2026, 12, 26, 10, 0, 0)

    with app.app_context():
        task, _, _ = create_task(user_id, {"title": "Deep Work", "status": "Pending"})

        # 1. Start at 10:00:00
        ws, error = start_focus_session(user_id, task.id, now=t0)
        assert ws is not None and error is None
        assert ws.status == "Running"
        assert compute_elapsed_seconds(ws, now=t0 + timedelta(minutes=10)) == 600

        # 2. Pause after 10 minutes (10:10:00)
        ok, err = pause_focus_session(ws, now=t0 + timedelta(minutes=10))
        assert ok is True and err is None
        assert ws.status == "Paused"
        assert ws.accumulated_seconds == 600

        # 8. Paused for 25 minutes -> elapsed time MUST remain frozen at 600s!
        assert compute_elapsed_seconds(ws, now=t0 + timedelta(minutes=35)) == 600

        # 3. Resume at 10:35:00
        ok, err = resume_focus_session(ws, now=t0 + timedelta(minutes=35))
        assert ok is True and err is None
        assert ws.status == "Running"

        # Work 5 more minutes (10:40:00) -> pause again -> total = 900s (15m)
        pause_focus_session(ws, now=t0 + timedelta(minutes=40))
        assert ws.accumulated_seconds == 900

        # Resume at 10:50:00, work 2m 30s, complete at 10:52:30 -> total = 1050s (17m 30s)
        resume_focus_session(ws, now=t0 + timedelta(minutes=50))
        ok, err = complete_focus_session(ws, now=t0 + timedelta(minutes=52, seconds=30))
        assert ok is True and err is None
        assert ws.status == "Completed"
        assert ws.accumulated_seconds == 1050
        assert ws.completed_at == t0 + timedelta(minutes=52, seconds=30)

        # 9. Task must NOT be marked Completed automatically!
        refreshed_task = db.session.get(Task, task.id)
        assert refreshed_task.status == "Pending"

        # Completed focus time map reflects 1050s
        assert get_task_focus_seconds_map(user_id) == {task.id: 1050}


# --- Scenario 5 & 11: Cancel & Session History ---


def test_cancel_session_and_history_excludes_cancelled_from_totals(app):
    user_id = _create_user(app)
    t0 = datetime(2026, 12, 26, 11, 0, 0)

    with app.app_context():
        task, _, _ = create_task(user_id, {"title": "Study SQL", "status": "In Progress"})

        ws1, _ = start_focus_session(user_id, task.id, now=t0)
        complete_focus_session(ws1, now=t0 + timedelta(minutes=20))

        ws2, _ = start_focus_session(user_id, task.id, now=t0 + timedelta(hours=1))
        ok, err = cancel_focus_session(ws2, now=t0 + timedelta(hours=1, minutes=5))
        assert ok is True and err is None
        assert ws2.status == "Cancelled"

        # History contains both finished sessions, newest first
        history = get_session_history(user_id)
        assert len(history) == 2
        assert [h.status for h in history] == ["Cancelled", "Completed"]

        # Only Completed sessions count toward task focus time (20m = 1200s)
        assert get_task_focus_seconds_map(user_id) == {task.id: 1200}


# --- Scenarios 6 & 7: Browser Refresh While Running & Paused (HTTP) ---


def test_refresh_while_running_and_paused_keeps_server_state(client, app):
    user_id = _create_user(app)
    with app.app_context():
        task, _, _ = create_task(user_id, {"title": "Write Notes", "status": "Pending"})
        task_id = task.id

    _login(client)

    # Start session via HTTP
    res = client.post("/focus/start", data={"task_id": str(task_id)}, follow_redirects=True)
    assert res.status_code == 200
    assert b"Focus Session Running" in res.data

    # Simulate 2 minutes already elapsed in DB
    with app.app_context():
        ws = db.session.query(WorkSession).filter_by(user_id=user_id).first()
        assert ws is not None
        ws_id = ws.id
        past = utc_now_naive() - timedelta(seconds=125)
        ws.started_at = past
        ws.resumed_at = past
        db.session.commit()

    # 6. Browser refresh while Running -> server sends >=125 elapsed seconds
    refresh_running = client.get("/focus/")
    assert refresh_running.status_code == 200
    assert b"Focus Session Running" in refresh_running.data
    assert b"00:02:0" in refresh_running.data

    # Pause via HTTP
    res = client.post(f"/focus/{ws_id}/pause", follow_redirects=True)
    assert res.status_code == 200
    assert b"Session Paused" in res.data

    # 7. Browser refresh while Paused -> stays Paused with saved seconds
    refresh_paused = client.get("/focus/")
    assert refresh_paused.status_code == 200
    assert b"Session Paused" in refresh_paused.data
    assert b'data-session-status="Paused"' in refresh_paused.data

    # Complete via HTTP -> shows in session history & task list
    res = client.post(f"/focus/{ws_id}/complete", follow_redirects=True)
    assert res.status_code == 200
    assert b"Session completed!" in res.data
    assert b"Focus Session History" in res.data
    assert b"Write Notes" in res.data

    # Accumulated focus time shows on My Tasks page too
    tasks_page = client.get("/tasks/")
    assert tasks_page.status_code == 200
    assert b"2m" in tasks_page.data


# --- Scenario 10: Prevent Multiple Simultaneous Active Sessions ---


def test_cannot_start_second_active_session_for_same_user(app):
    user_id = _create_user(app)
    with app.app_context():
        t1, _, _ = create_task(user_id, {"title": "First Task", "status": "Pending"})
        t2, _, _ = create_task(user_id, {"title": "Second Task", "status": "Pending"})

        ws1, err1 = start_focus_session(user_id, t1.id)
        assert ws1 is not None and err1 is None

        # Blocked while Running
        ws2, err2 = start_focus_session(user_id, t2.id)
        assert ws2 is None and "already have an active focus session" in err2

        # Still blocked while Paused
        pause_focus_session(ws1)
        ws3, err3 = start_focus_session(user_id, t2.id)
        assert ws3 is None and "already have an active focus session" in err3

        # Allowed again once completed
        complete_focus_session(ws1)
        ws4, err4 = start_focus_session(user_id, t2.id)
        assert ws4 is not None and err4 is None


def test_cannot_start_focus_on_completed_task(app):
    user_id = _create_user(app)
    with app.app_context():
        done, _, _ = create_task(user_id, {"title": "Finished", "status": "Completed"})
        ws, error = start_focus_session(user_id, done.id)
        assert ws is None and "completed task" in error.lower()


# --- Scenario 12: Strict Two-User Isolation ---


def test_two_users_cannot_access_or_control_each_others_sessions(client, app):
    alice_id = _create_user(app, username="alice", email="alice@example.com")
    bob_id = _create_user(app, username="bob", email="bob@example.com")

    with app.app_context():
        alice_task, _, _ = create_task(alice_id, {"title": "Alice Focus Task", "status": "Pending"})
        alice_ws, _ = start_focus_session(alice_id, alice_task.id)
        alice_ws_id = alice_ws.id
        alice_task_id = alice_task.id

    _login(client, email="bob@example.com")

    # Bob cannot see Alice's active session or start focus on Alice's task
    bob_page = client.get("/focus/")
    assert bob_page.status_code == 200
    assert b"Alice Focus Task" not in bob_page.data

    res_start_other = client.post("/focus/start", data={"task_id": str(alice_task_id)}, follow_redirects=True)
    assert b"do not have access" in res_start_other.data

    # Bob gets 404 trying to pause, resume, complete, or cancel Alice's session
    for action in ("pause", "resume", "complete", "cancel"):
        assert client.post(f"/focus/{alice_ws_id}/{action}", follow_redirects=False).status_code == 404

    # Alice's session remains untouched and Running
    with app.app_context():
        still_running = db.session.get(WorkSession, alice_ws_id)
        assert still_running is not None
        assert still_running.user_id == alice_id
        assert still_running.status == "Running"
        assert get_session_history(bob_id) == []


# --- Navigation & UI Consistency Smoke Check ---


def test_navigation_and_only_implemented_sidebar_links(client, app):
    _create_user(app)
    _login(client)

    for url in ("/dashboard", "/tasks/", "/tasks/new", "/focus/"):
        res = client.get(url)
        assert res.status_code == 200
        assert b"Dashboard" in res.data
        assert b"My Tasks" in res.data
        assert b"Recommendations" in res.data
        assert b"Focus Mode" in res.data
        # Unimplemented Modules 6 & 7 must NOT appear as clickable links
        assert b'href="/analytics"' not in res.data
        assert b'href="/notifications"' not in res.data
        assert b'href="/settings"' not in res.data
