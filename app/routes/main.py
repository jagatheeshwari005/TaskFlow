"""Core application routes (home redirect, dashboard, and time-based recommendations)."""

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.models.task import Task
from app.services.focus_service import format_duration_human, get_task_focus_seconds_map
from app.services.recommendation_service import (
    QUICK_TIME_PRESETS,
    parse_available_minutes,
    recommend_next_task,
)
from app.services.task_service import get_task_counts

main_bp = Blueprint("main", __name__)

RECOMMENDATION_SESSION_KEY = "recommendation_state"


def _load_shown_ids(user_id: int, available_minutes: int) -> list[int]:
    """Return previously shown task IDs only if they match this user and duration."""
    state = session.get(RECOMMENDATION_SESSION_KEY)
    if not isinstance(state, dict):
        return []
    if state.get("user_id") != user_id:
        return []
    if state.get("available_minutes") != available_minutes:
        return []
    raw_ids = state.get("shown_task_ids", [])
    return [int(tid) for tid in raw_ids if isinstance(tid, int)]


def _save_shown_ids(user_id: int, available_minutes: int, shown_ids: list[int]) -> None:
    """Persist shown task IDs for 'Suggest Another Task' within the user's session."""
    session[RECOMMENDATION_SESSION_KEY] = {
        "user_id": user_id,
        "available_minutes": available_minutes,
        "shown_task_ids": shown_ids,
    }


@main_bp.route("/")
def home():
    """Send visitors to the dashboard if logged in, or to the login page."""
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    return redirect(url_for("auth.login"))


def _get_dashboard_context(
    user,
    available_minutes_input: str = "",
    recommendation_outcome=None,
) -> dict:
    """Build real dashboard data (no fake stats) for the logged-in user."""
    counts = get_task_counts(user.id)
    recent_tasks = (
        db.session.query(Task)
        .filter(Task.user_id == user.id)
        .order_by(Task.updated_at.desc(), Task.id.desc())
        .limit(5)
        .all()
    )
    focus_map = get_task_focus_seconds_map(user.id)
    return {
        "user": user,
        "counts": counts,
        "recent_tasks": recent_tasks,
        "focus_map": focus_map,
        "format_duration_human": format_duration_human,
        "time_presets": QUICK_TIME_PRESETS,
        "available_minutes_input": available_minutes_input,
        "recommendation_outcome": recommendation_outcome,
    }


@main_bp.route("/dashboard")
@login_required
def dashboard():
    """Protected dashboard page scoped strictly to the logged-in user."""
    return render_template("dashboard/index.html", **_get_dashboard_context(current_user))


@main_bp.route("/dashboard/recommend", methods=["POST"])
@login_required
def recommend():
    """Handle 'Find My Next Task' and 'Suggest Another Task' requests."""
    raw_minutes = request.form.get("available_minutes", "")
    action = (request.form.get("action") or "find").strip().lower()

    available_minutes, error = parse_available_minutes(raw_minutes)

    if error:
        flash(error, "danger")
        return (
            render_template(
                "dashboard/index.html",
                **_get_dashboard_context(
                    current_user,
                    available_minutes_input=raw_minutes.strip(),
                    recommendation_outcome=None,
                ),
            ),
            400,
        )

    if action == "next":
        shown_ids = _load_shown_ids(current_user.id, available_minutes)
    else:
        shown_ids = []

    outcome = recommend_next_task(
        current_user.id,
        available_minutes,
        shown_task_ids=shown_ids,
    )
    _save_shown_ids(current_user.id, available_minutes, outcome.shown_task_ids)

    return render_template(
        "dashboard/index.html",
        **_get_dashboard_context(
            current_user,
            available_minutes_input=str(available_minutes),
            recommendation_outcome=outcome,
        ),
    )
