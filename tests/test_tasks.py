"""Automated tests for Module 2: Task model, CRUD, filters, and user isolation."""

from datetime import datetime, timedelta

import pytest

from app import create_app
from app.config import TestConfig
from app.extensions import db
from app.models.task import Task
from app.services.auth_service import register_user
from app.services.task_service import (
    create_task,
    get_task_counts,
    list_tasks_for_user,
    validate_task_data,
)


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
    """Return a Flask test client."""
    return app.test_client()


def _create_and_login(client, app, username="alice", email="alice@example.com", password="Password123"):
    with app.app_context():
        user, errors = register_user(username, email, password, password)
        assert user is not None and errors == []
        user_id = user.id

    res = client.post(
        "/login",
        data={"identifier": email, "password": password},
        follow_redirects=False,
    )
    assert res.status_code == 302
    return user_id


def _logout(client):
    return client.post("/logout", follow_redirects=False)


def test_task_routes_require_login(client):
    for url in ("/tasks/", "/tasks/new", "/tasks/1/edit"):
        res = client.get(url, follow_redirects=False)
        assert res.status_code == 302
        assert "/login" in res.headers["Location"]

    res = client.post("/tasks/1/delete", follow_redirects=False)
    assert res.status_code == 302
    assert "/login" in res.headers["Location"]


def test_empty_task_list_shows_empty_state(client, app):
    _create_and_login(client, app)
    res = client.get("/tasks/")
    assert res.status_code == 200
    assert b"No tasks yet" in res.data
    assert b"Create Your First Task" in res.data


def test_add_view_edit_delete_task_http_flow(client, app):
    user_id = _create_and_login(client, app)
    future_deadline = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")

    # 1. Add task
    res = client.post(
        "/tasks/new",
        data={
            "title": "Build Module 2",
            "description": "Implement full CRUD with SQLAlchemy",
            "category": "Study",
            "deadline": future_deadline,
            "importance": "High",
            "estimated_duration": "90",
            "status": "Pending",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Build Module 2" in res.data
    assert b"Study" in res.data
    assert b"High" in res.data
    assert b"1h 30m" in res.data
    assert b"Pending" in res.data

    with app.app_context():
        task = db.session.query(Task).filter_by(user_id=user_id).first()
        assert task is not None
        task_id = task.id
        assert task.owner.username == "alice"
        assert task.is_overdue is False

    # 2. Load Edit page
    res = client.get(f"/tasks/{task_id}/edit")
    assert res.status_code == 200
    assert b"Build Module 2" in res.data

    # 3. Edit task
    res = client.post(
        f"/tasks/{task_id}/edit",
        data={
            "title": "Build Module 2 Updated",
            "description": "Now in progress",
            "category": "Work",
            "deadline": future_deadline,
            "importance": "Medium",
            "estimated_duration": "45",
            "status": "In Progress",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Build Module 2 Updated" in res.data
    assert b"Work" in res.data
    assert b"Medium" in res.data
    assert b"45 min" in res.data
    assert b"In Progress" in res.data

    # 4. Delete task
    res = client.post(f"/tasks/{task_id}/delete", follow_redirects=True)
    assert res.status_code == 200
    assert b"No tasks yet" in res.data

    with app.app_context():
        assert db.session.get(Task, task_id) is None


def test_filter_tasks_including_overdue_and_empty_filter(client, app):
    user_id = _create_and_login(client, app)
    past_dt = (datetime.now() - timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M")
    future_dt = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")

    with app.app_context():
        create_task(
            user_id,
            {"title": "Pending Task", "status": "Pending", "deadline": future_dt, "importance": "Low"},
        )
        create_task(
            user_id,
            {"title": "Active Task", "status": "In Progress", "importance": "Medium"},
        )
        create_task(
            user_id,
            {"title": "Done Past Task", "status": "Completed", "deadline": past_dt, "importance": "High"},
        )
        create_task(
            user_id,
            {"title": "Late Task", "status": "Pending", "deadline": past_dt, "importance": "High"},
        )

        counts = get_task_counts(user_id)
        assert counts == {
            "all": 4,
            "pending": 2,
            "in_progress": 1,
            "completed": 1,
            "overdue": 1,  # Completed past task must NOT count as overdue
            "high_priority": 1,  # Only Late Task is active High priority
        }

        overdue_tasks, active_filter, _ = list_tasks_for_user(user_id, "overdue")
        assert active_filter == "overdue"
        assert [t.title for t in overdue_tasks] == ["Late Task"]

        # Unknown filter falls back safely to 'all'
        _, fallback_filter, _ = list_tasks_for_user(user_id, "bogus")
        assert fallback_filter == "all"

    # HTTP checks for filter pills and overdue badge
    res = client.get("/tasks/?filter=overdue")
    assert res.status_code == 200
    assert b"Late Task" in res.data
    assert b"Overdue" in res.data
    assert b"Done Past Task" not in res.data
    assert b"Active Task" not in res.data

    res = client.get("/tasks/?filter=completed")
    assert res.status_code == 200
    assert b"Done Past Task" in res.data
    assert b"Late Task" not in res.data

    res = client.get("/tasks/?filter=in_progress")
    assert res.status_code == 200
    assert b"Active Task" in res.data
    assert b"Pending Task" not in res.data

    res = client.get("/tasks/?filter=pending")
    assert res.status_code == 200
    assert b"Pending Task" in res.data
    assert b"Late Task" in res.data
    assert b"Done Past Task" not in res.data


def test_filter_empty_state_message(client, app):
    user_id = _create_and_login(client, app)
    with app.app_context():
        create_task(user_id, {"title": "Only Pending", "status": "Pending"})

    res = client.get("/tasks/?filter=completed")
    assert res.status_code == 200
    assert b"No tasks match this filter" in res.data
    assert b"Show All Tasks" in res.data


def test_invalid_task_submissions_return_400_and_preserve_input(client, app):
    _create_and_login(client, app)

    # Service-level validation checks
    _, errors, _ = validate_task_data(
        {
            "title": "   ",
            "deadline": "not-a-date",
            "importance": "Urgent",
            "estimated_duration": "-10",
            "status": "Archived",
        }
    )
    assert len(errors) == 5

    # HTTP-level invalid submission
    res = client.post(
        "/tasks/new",
        data={
            "title": "",
            "description": "Keep this note",
            "category": "Personal",
            "deadline": "2026-99-99T99:99",
            "importance": "High",
            "estimated_duration": "abc",
            "status": "Pending",
        },
        follow_redirects=False,
    )
    assert res.status_code == 400
    assert b"Task title is required." in res.data
    assert b"Keep this note" in res.data
    assert b"Personal" in res.data


def test_user_isolation_and_unauthorized_access_blocked(client, app):
    # Alice creates a private task
    alice_id = _create_and_login(client, app, username="alice", email="alice@example.com")
    with app.app_context():
        alice_task, errors, _ = create_task(
            alice_id,
            {"title": "Alice Secret Task", "category": "Personal", "status": "Pending"},
        )
        assert errors == []
        alice_task_id = alice_task.id

    _logout(client)

    # Bob registers and logs in
    bob_id = _create_and_login(client, app, username="bob", email="bob@example.com")
    with app.app_context():
        bob_task, errors, _ = create_task(
            bob_id,
            {"title": "Bob Public Task", "category": "Work", "status": "Pending"},
        )
        assert errors == []

    # Bob sees only his own task on /tasks/ and /dashboard
    res = client.get("/tasks/")
    assert res.status_code == 200
    assert b"Bob Public Task" in res.data
    assert b"Alice Secret Task" not in res.data

    # Bob tries to view, edit, or delete Alice's task by guessing her task ID
    assert client.get(f"/tasks/{alice_task_id}/edit").status_code == 404
    assert (
        client.post(
            f"/tasks/{alice_task_id}/edit",
            data={"title": "Hacked", "importance": "High", "status": "Completed"},
        ).status_code
        == 404
    )
    assert client.post(f"/tasks/{alice_task_id}/delete").status_code == 404

    # Alice's task must remain completely untouched
    with app.app_context():
        still_there = db.session.get(Task, alice_task_id)
        assert still_there is not None
        assert still_there.title == "Alice Secret Task"
        assert still_there.user_id == alice_id


def test_dashboard_shows_live_task_counts(client, app):
    user_id = _create_and_login(client, app)
    past_dt = (datetime.now() - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")

    with app.app_context():
        create_task(user_id, {"title": "Overdue One", "deadline": past_dt, "status": "Pending"})
        create_task(user_id, {"title": "Active One", "status": "In Progress"})

    res = client.get("/dashboard")
    assert res.status_code == 200
    assert b"Hello, alice" in res.data
    assert b"All Tasks" in res.data
    assert b"Overdue" in res.data
