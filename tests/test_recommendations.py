"""Automated tests for Module 4: Available-time-based task recommendation."""

from datetime import datetime, timedelta

import pytest

from app import create_app
from app.config import TestConfig
from app.extensions import db
from app.services.auth_service import register_user
from app.services.recommendation_service import (
    parse_available_minutes,
    recommend_next_task,
)
from app.services.task_service import create_task

FIXED_NOW = datetime(2026, 12, 24, 12, 0, 0)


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


def _fmt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M")


# --- Validation & Auth ---


def test_recommend_route_requires_login(client):
    res = client.post("/dashboard/recommend", data={"available_minutes": "30"}, follow_redirects=False)
    assert res.status_code == 302
    assert "/login" in res.headers["Location"]


def test_available_minutes_validation(client, app):
    for bad in ("", "   ", "0", "-15", "abc", "12.5", "1441"):
        minutes, error = parse_available_minutes(bad)
        assert minutes is None and error is not None

    _create_user(app)
    _login(client)
    res = client.post("/dashboard/recommend", data={"available_minutes": "-5"}, follow_redirects=False)
    assert res.status_code == 400
    assert b"at least 1 minute" in res.data


# --- Scenarios 1-5: Time Fitting ---


def test_1_2_3_4_5_available_time_windows_and_remaining_minutes(app):
    user_id = _create_user(app)
    with app.app_context():
        create_task(user_id, {"title": "Quick 15", "estimated_duration": "15", "importance": "Medium"})
        create_task(user_id, {"title": "Focus 30", "estimated_duration": "30", "importance": "Medium"})
        create_task(user_id, {"title": "Deep 60", "estimated_duration": "60", "importance": "Medium"})

        # 1. 15 min available -> only Quick 15 fits (exact fit)
        r15 = recommend_next_task(user_id, 15, now=FIXED_NOW)
        assert r15.status == "recommended"
        assert r15.recommendation.task.title == "Quick 15"
        assert r15.recommendation.remaining_minutes == 0
        assert r15.total_fitting == 1
        assert len(r15.longer_tasks) == 2

        # 2. 30 min available -> Focus 30 wins via exact-fit bonus (+10)
        r30 = recommend_next_task(user_id, 30, now=FIXED_NOW)
        assert r30.status == "recommended"
        assert r30.recommendation.task.title == "Focus 30"
        assert r30.recommendation.remaining_minutes == 0
        assert r30.total_fitting == 2

        # 3. 60 min available -> Deep 60 wins via exact-fit bonus (+10)
        r60 = recommend_next_task(user_id, 60, now=FIXED_NOW)
        assert r60.status == "recommended"
        assert r60.recommendation.task.title == "Deep 60"
        assert r60.recommendation.remaining_minutes == 0
        assert r60.total_fitting == 3

        # 5. Less than available time -> 20 min free with only Quick 15 fitting
        r20 = recommend_next_task(user_id, 20, now=FIXED_NOW)
        assert r20.recommendation.task.title == "Quick 15"
        assert r20.recommendation.remaining_minutes == 5
        assert "5 min" in r20.recommendation.explanation


# --- Scenarios 6-7: Empty / Exceeds Available Time ---


def test_6_all_tasks_exceed_available_time(client, app):
    user_id = _create_user(app)
    with app.app_context():
        create_task(user_id, {"title": "Long Essay", "estimated_duration": "90", "importance": "High"})

    _login(client)
    res = client.post(
        "/dashboard/recommend",
        data={"available_minutes": "20", "action": "find"},
    )
    assert res.status_code == 200
    assert b"No suitable task found for your available time." in res.data
    assert b"Long Essay" in res.data
    assert b"Too long for 20 min" in res.data


def test_7_no_pending_tasks_when_empty_or_all_completed(app):
    user_id = _create_user(app)
    with app.app_context():
        empty_res = recommend_next_task(user_id, 30, now=FIXED_NOW)
        assert empty_res.status == "no_pending_tasks"

        create_task(
            user_id,
            {"title": "Already Done", "estimated_duration": "15", "status": "Completed"},
        )
        done_res = recommend_next_task(user_id, 30, now=FIXED_NOW)
        assert done_res.status == "no_pending_tasks"


# --- Scenarios 8-11: Priority, Deadlines, Overdue, Manual Override ---


def test_8_high_priority_beats_low_priority(app):
    user_id = _create_user(app)
    soon_deadline = _fmt(FIXED_NOW + timedelta(hours=12))
    with app.app_context():
        create_task(
            user_id,
            {"title": "Low Task", "estimated_duration": "30", "importance": "Low"},
        )
        create_task(
            user_id,
            {
                "title": "High Task",
                "estimated_duration": "30",
                "importance": "High",
                "deadline": soon_deadline,
            },
        )

        res = recommend_next_task(user_id, 30, now=FIXED_NOW)
        assert res.recommendation.task.title == "High Task"
        assert res.recommendation.effective_priority == "High"


def test_9_and_10_approaching_deadline_and_overdue_ranking(app):
    user_id = _create_user(app)
    with app.app_context():
        create_task(
            user_id,
            {
                "title": "Due in 5 Days",
                "estimated_duration": "20",
                "importance": "Medium",
                "deadline": _fmt(FIXED_NOW + timedelta(days=5)),
            },
        )
        create_task(
            user_id,
            {
                "title": "Due in 12 Hours",
                "estimated_duration": "20",
                "importance": "Medium",
                "deadline": _fmt(FIXED_NOW + timedelta(hours=12)),
            },
        )
        res_soon = recommend_next_task(user_id, 30, now=FIXED_NOW)
        assert res_soon.recommendation.task.title == "Due in 12 Hours"
        assert "24 hours" in res_soon.recommendation.explanation

        # Add an overdue task -> must beat due-in-12h task and explain overdue urgency
        create_task(
            user_id,
            {
                "title": "Overdue Task",
                "estimated_duration": "20",
                "importance": "Medium",
                "deadline": _fmt(FIXED_NOW - timedelta(hours=2)),
            },
        )
        res_overdue = recommend_next_task(user_id, 30, now=FIXED_NOW)
        assert res_overdue.recommendation.task.title == "Overdue Task"
        assert res_overdue.recommendation.is_overdue is True
        assert "overdue" in res_overdue.recommendation.explanation.lower()


def test_11_manual_priority_override_is_respected(app):
    user_id = _create_user(app)
    with app.app_context():
        create_task(
            user_id,
            {"title": "Normally Medium", "estimated_duration": "25", "importance": "Medium"},
        )
        create_task(
            user_id,
            {
                "title": "Manually High",
                "estimated_duration": "25",
                "importance": "Low",
                "manual_priority_override": "High",
            },
        )

        res = recommend_next_task(user_id, 30, now=FIXED_NOW)
        assert res.recommendation.task.title == "Manually High"
        assert res.recommendation.effective_priority == "High"
        assert "manual override" in res.recommendation.explanation.lower()


# --- Scenarios 12-13: User Isolation & Suggest Another Task ---


def test_12_two_users_get_separate_recommendations(client, app):
    alice_id = _create_user(app, username="alice", email="alice@example.com")
    bob_id = _create_user(app, username="bob", email="bob@example.com")

    with app.app_context():
        create_task(alice_id, {"title": "Alice Only Task", "estimated_duration": "15", "importance": "High"})
        create_task(bob_id, {"title": "Bob Only Task", "estimated_duration": "15", "importance": "High"})

    _login(client, email="alice@example.com")
    res_alice = client.post("/dashboard/recommend", data={"available_minutes": "30", "action": "find"})
    assert b"Alice Only Task" in res_alice.data
    assert b"Bob Only Task" not in res_alice.data

    _logout(client)

    _login(client, email="bob@example.com")
    res_bob = client.post("/dashboard/recommend", data={"available_minutes": "30", "action": "find"})
    assert b"Bob Only Task" in res_bob.data
    assert b"Alice Only Task" not in res_bob.data


def test_13_suggest_another_task_cycles_without_premature_repeats(client, app):
    user_id = _create_user(app)
    with app.app_context():
        create_task(user_id, {"title": "Task Alpha", "estimated_duration": "20", "importance": "High"})
        create_task(user_id, {"title": "Task Beta", "estimated_duration": "20", "importance": "Medium"})
        create_task(user_id, {"title": "Task Gamma", "estimated_duration": "20", "importance": "Low"})

    _login(client)

    r1 = client.post("/dashboard/recommend", data={"available_minutes": "30", "action": "find"})
    assert b"Task Alpha" in r1.data
    assert b"Option 1 of 3" in r1.data

    r2 = client.post("/dashboard/recommend", data={"available_minutes": "30", "action": "next"})
    assert b"Task Beta" in r2.data
    assert b"Option 2 of 3" in r2.data

    r3 = client.post("/dashboard/recommend", data={"available_minutes": "30", "action": "next"})
    assert b"Task Gamma" in r3.data
    assert b"Option 3 of 3" in r3.data

    # After viewing all 3, cycles back cleanly with notice
    r4 = client.post("/dashboard/recommend", data={"available_minutes": "30", "action": "next"})
    assert b"Task Alpha" in r4.data
    assert b"starting again from the top recommendation" in r4.data


def test_single_fitting_task_notice_on_suggest_another(client, app):
    user_id = _create_user(app)
    with app.app_context():
        create_task(user_id, {"title": "Solo Task", "estimated_duration": "15", "importance": "Medium"})

    _login(client)
    client.post("/dashboard/recommend", data={"available_minutes": "30", "action": "find"})
    r2 = client.post("/dashboard/recommend", data={"available_minutes": "30", "action": "next"})
    assert b"Solo Task" in r2.data
    assert b"only suitable task" in r2.data
