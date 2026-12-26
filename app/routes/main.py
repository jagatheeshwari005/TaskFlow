"""Core application routes (home redirect, dashboard, and time-based recommendations)."""

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required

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


@main_bp.route("/dashboard")
@login_required
def dashboard():
    """Protected dashboard page scoped strictly to the logged-in user."""
    counts = get_task_counts(current_user.id)
    return render_template(
        "dashboard/index.html",
        user=current_user,
        counts=counts,
        time_presets=QUICK_TIME_PRESETS,
        available_minutes_input="",
        recommendation_outcome=None,
    )


@main_bp.route("/dashboard/recommend", methods=["POST"])
@login_required
def recommend():
    """Handle 'Find My Next Task' and 'Suggest Another Task' requests."""
    raw_minutes = request.form.get("available_minutes", "")
    action = (request.form.get("action") or "find").strip().lower()

    available_minutes, error = parse_available_minutes(raw_minutes)
    counts = get_task_counts(current_user.id)

    if error:
        flash(error, "danger")
        return (
            render_template(
                "dashboard/index.html",
                user=current_user,
                counts=counts,
                time_presets=QUICK_TIME_PRESETS,
                available_minutes_input=raw_minutes.strip(),
                recommendation_outcome=None,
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
        user=current_user,
        counts=counts,
        time_presets=QUICK_TIME_PRESETS,
        available_minutes_input=str(available_minutes),
        recommendation_outcome=outcome,
    )
