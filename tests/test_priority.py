"""Automated tests for Module 3: Rule-based automatic priority engine."""

from datetime import datetime, timedelta

import pytest

from app import create_app
from app.config import TestConfig
from app.extensions import db
from app.models.task import Task
from app.services.auth_service import register_user
from app.services.priority_service import calculate_priority
from app.services.task_service import create_task, get_task_counts

FIXED_NOW = datetime(2026, 12, 24, 12, 0, 0)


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


# --- Pure Priority Engine Unit Tests (Scenarios 1-7) ---


def test_1_overdue_high_importance_task():
    result = calculate_priority(
        deadline=FIXED_NOW - timedelta(hours=3),
        importance="High",
        estimated_duration=25,
        status="Pending",
        now=FIXED_NOW,
    )
    assert result.is_active is True
    assert result.score == 85  # 50 + 30 + 5
    assert result.suggested_priority == "High"
    assert "overdue" in result.explanation.lower()
    assert "high" in result.explanation.lower()


def test_2_task_due_within_24_hours():
    result = calculate_priority(
        deadline=FIXED_NOW + timedelta(hours=12),
        importance="Medium",
        estimated_duration=45,
        status="Pending",
        now=FIXED_NOW,
    )
    assert result.score == 63  # 40 + 20 + 3
    assert result.suggested_priority == "High"
    assert "24 hours" in result.explanation


def test_3_task_due_within_three_days():
    result = calculate_priority(
        deadline=FIXED_NOW + timedelta(days=2),
        importance="Medium",
        estimated_duration=90,
        status="Pending",
        now=FIXED_NOW,
    )
    assert result.score == 45  # 25 + 20 + 0
    assert result.suggested_priority == "Medium"
    assert "3 days" in result.explanation


def test_4_task_due_within_seven_days():
    result = calculate_priority(
        deadline=FIXED_NOW + timedelta(days=5),
        importance="Medium",
        estimated_duration=None,
        status="Pending",
        now=FIXED_NOW,
    )
    assert result.score == 30  # 10 + 20 + 0
    assert result.suggested_priority == "Medium"
    assert "7 days" in result.explanation


def test_5_low_importance_distant_deadline():
    result = calculate_priority(
        deadline=FIXED_NOW + timedelta(days=20),
        importance="Low",
        estimated_duration=120,
        status="Pending",
        now=FIXED_NOW,
    )
    assert result.score == 10  # 0 + 10 + 0
    assert result.suggested_priority == "Low"
    assert "more than 7 days" in result.explanation.lower()
    assert "low" in result.explanation.lower()


def test_6_task_without_deadline_gets_no_deadline_points():
    low_result = calculate_priority(
        deadline=None,
        importance="Low",
        estimated_duration=None,
        status="Pending",
        now=FIXED_NOW,
    )
    assert low_result.score == 10
    assert low_result.suggested_priority == "Low"
    assert "no deadline" in low_result.explanation.lower()

    high_result = calculate_priority(
        deadline=None,
        importance="High",
        estimated_duration=15,
        status="In Progress",
        now=FIXED_NOW,
    )
    assert high_result.score == 35  # 0 + 30 + 5
    assert high_result.suggested_priority == "Medium"
    assert "in progress" in high_result.explanation.lower()


def test_7_completed_task_is_not_active_priority():
    result = calculate_priority(
        deadline=FIXED_NOW - timedelta(days=2),
        importance="High",
        estimated_duration=15,
        status="Completed",
        now=FIXED_NOW,
    )
    assert result.is_active is False
    assert result.score == 0
    assert result.suggested_priority == "Low"
    assert "completed" in result.explanation.lower()


# --- Integration Tests (Scenarios 8-10 + Recalculation on Edit) ---


def test_8_and_9_manual_override_preserves_suggestion_and_resets(client, app):
    user_id = _create_and_login(client, app)
    far_deadline = (datetime.now() + timedelta(days=20)).strftime("%Y-%m-%dT%H:%M")

    with app.app_context():
        task, errors, _ = create_task(
            user_id,
            {
                "title": "Distant Low Task",
                "deadline": far_deadline,
                "importance": "Low",
                "estimated_duration": "120",
                "status": "Pending",
            },
        )
        assert errors == []
        assert task.suggested_priority == "Low"
        assert task.priority_score == 10
        assert task.effective_priority == "Low"
        task_id = task.id

    # Override priority manually to High
    res = client.post(
        f"/tasks/{task_id}/priority",
        data={"priority_override": "High", "filter": "all"},
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Override" in res.data
    assert b"Suggested:" in res.data

    with app.app_context():
        refreshed = db.session.get(Task, task_id)
        assert refreshed.suggested_priority == "Low"  # Suggestion NOT overwritten!
        assert refreshed.priority_score == 10
        assert refreshed.manual_priority_override == "High"
        assert refreshed.effective_priority == "High"
        assert get_task_counts(user_id)["high_priority"] == 1

    # Reset back to automatic
    res = client.post(
        f"/tasks/{task_id}/priority",
        data={"priority_override": "auto", "filter": "all"},
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"reset to automatic" in res.data

    with app.app_context():
        refreshed = db.session.get(Task, task_id)
        assert refreshed.manual_priority_override is None
        assert refreshed.suggested_priority == "Low"
        assert refreshed.effective_priority == "Low"
        assert get_task_counts(user_id)["high_priority"] == 0


def test_suggestion_recalculates_when_task_details_change(client, app):
    user_id = _create_and_login(client, app)
    far_deadline = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%dT%H:%M")
    past_deadline = (datetime.now() - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")

    with app.app_context():
        task, _, _ = create_task(
            user_id,
            {
                "title": "Report",
                "deadline": far_deadline,
                "importance": "Low",
                "status": "Pending",
            },
        )
        assert task.suggested_priority == "Low"
        task_id = task.id

    # Edit deadline to overdue & importance to High
    res = client.post(
        f"/tasks/{task_id}/edit",
        data={
            "title": "Report",
            "deadline": past_deadline,
            "importance": "High",
            "estimated_duration": "20",
            "status": "Pending",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"85 pts" in res.data

    with app.app_context():
        updated = db.session.get(Task, task_id)
        assert updated.suggested_priority == "High"
        assert updated.priority_score == 85

    # Mark task completed -> must no longer be active priority
    res = client.post(
        f"/tasks/{task_id}/edit",
        data={
            "title": "Report",
            "deadline": past_deadline,
            "importance": "High",
            "estimated_duration": "20",
            "status": "Completed",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Inactive (Done)" in res.data

    with app.app_context():
        completed = db.session.get(Task, task_id)
        assert completed.priority_score == 0
        assert completed.suggested_priority == "Low"
        assert get_task_counts(user_id)["high_priority"] == 0


def test_10_two_users_cannot_access_or_override_each_others_priority(client, app):
    alice_id = _create_and_login(client, app, username="alice", email="alice@example.com")
    past_deadline = (datetime.now() - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")

    with app.app_context():
        alice_task, _, _ = create_task(
            alice_id,
            {
                "title": "Alice Urgent Task",
                "deadline": past_deadline,
                "importance": "High",
                "status": "Pending",
            },
        )
        alice_task_id = alice_task.id

    _logout(client)

    _create_and_login(client, app, username="bob", email="bob@example.com")

    # Bob cannot view Alice's task/priority on list or edit pages
    assert b"Alice Urgent Task" not in client.get("/tasks/").data
    assert client.get(f"/tasks/{alice_task_id}/edit").status_code == 404

    # Bob cannot override Alice's priority
    res = client.post(
        f"/tasks/{alice_task_id}/priority",
        data={"priority_override": "Low"},
        follow_redirects=False,
    )
    assert res.status_code == 404

    # Alice's priority stays intact
    with app.app_context():
        unchanged = db.session.get(Task, alice_task_id)
        assert unchanged.suggested_priority == "High"
        assert unchanged.manual_priority_override is None
        assert unchanged.priority_score == 80
