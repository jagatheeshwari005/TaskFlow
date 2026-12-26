"""Focus Mode routes: view stage, start, pause, resume, complete, and cancel sessions."""

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.services.focus_service import (
    cancel_focus_session,
    complete_focus_session,
    compute_elapsed_seconds,
    format_duration_hms,
    format_duration_human,
    get_active_session_for_user,
    get_focusable_tasks,
    get_session_history,
    get_task_focus_seconds_map,
    get_user_session,
    pause_focus_session,
    resume_focus_session,
    start_focus_session,
)
from app.services.task_service import get_user_task

focus_bp = Blueprint("focus", __name__, url_prefix="/focus")


@focus_bp.route("/")
@login_required
def index():
    """Display the distraction-free Focus Mode screen and session history."""
    active_session = get_active_session_for_user(current_user.id)
    focusable_tasks = get_focusable_tasks(current_user.id)
    focus_map = get_task_focus_seconds_map(current_user.id)
    history = get_session_history(current_user.id, limit=25)

    selected_task = None
    elapsed_seconds = 0
    initial_timer_display = "00:00:00"

    if active_session is not None:
        selected_task = active_session.task
        elapsed_seconds = compute_elapsed_seconds(active_session)
        initial_timer_display = format_duration_hms(elapsed_seconds)
    else:
        raw_task_id = request.args.get("task_id", "").strip()
        if raw_task_id:
            try:
                requested_id = int(raw_task_id)
            except ValueError:
                requested_id = None
            if requested_id is not None:
                candidate = get_user_task(current_user.id, requested_id)
                if candidate is not None and candidate.status != "Completed":
                    selected_task = candidate
                else:
                    flash("That task is unavailable for focus mode.", "warning")
        if selected_task is None and focusable_tasks:
            selected_task = focusable_tasks[0]

    selected_task_focus_seconds = (
        focus_map.get(selected_task.id, 0) if selected_task else 0
    )

    return render_template(
        "focus/index.html",
        active_session=active_session,
        selected_task=selected_task,
        focusable_tasks=focusable_tasks,
        focus_map=focus_map,
        selected_task_focus_seconds=selected_task_focus_seconds,
        elapsed_seconds=elapsed_seconds,
        initial_timer_display=initial_timer_display,
        history=history,
        format_duration_human=format_duration_human,
    )


@focus_bp.route("/start", methods=["POST"])
@login_required
def start():
    """Start a new focus session for a task owned by the current user."""
    raw_task_id = (request.form.get("task_id") or "").strip()
    try:
        task_id = int(raw_task_id)
    except ValueError:
        flash("Please choose a valid task before starting a focus session.", "danger")
        return redirect(url_for("focus.index"))

    work_session, error = start_focus_session(current_user.id, task_id)
    if error:
        flash(error, "warning")
        return redirect(url_for("focus.index"))

    flash(f"Focus session started for '{work_session.task.title}'.", "success")
    return redirect(url_for("focus.index"))


@focus_bp.route("/<int:session_id>/pause", methods=["POST"])
@login_required
def pause(session_id: int):
    """Pause the user's running focus session."""
    work_session = get_user_session(current_user.id, session_id)
    if work_session is None:
        abort(404)

    ok, error = pause_focus_session(work_session)
    if not ok:
        flash(error, "warning")
    else:
        flash("Focus session paused. Your elapsed time is saved.", "info")
    return redirect(url_for("focus.index"))


@focus_bp.route("/<int:session_id>/resume", methods=["POST"])
@login_required
def resume(session_id: int):
    """Resume the user's paused focus session."""
    work_session = get_user_session(current_user.id, session_id)
    if work_session is None:
        abort(404)

    ok, error = resume_focus_session(work_session)
    if not ok:
        flash(error, "warning")
    else:
        flash("Focus session resumed. Stay in the zone!", "success")
    return redirect(url_for("focus.index"))


@focus_bp.route("/<int:session_id>/complete", methods=["POST"])
@login_required
def complete(session_id: int):
    """Complete the active focus session and record its actual work time."""
    work_session = get_user_session(current_user.id, session_id)
    if work_session is None:
        abort(404)

    ok, error = complete_focus_session(work_session)
    if not ok:
        flash(error, "warning")
    else:
        duration_label = format_duration_human(work_session.accumulated_seconds)
        flash(
            f"Session completed! Recorded {duration_label} on '{work_session.task.title}'. "
            "You can update the task status whenever you're ready.",
            "success",
        )
    return redirect(url_for("focus.index"))


@focus_bp.route("/<int:session_id>/cancel", methods=["POST"])
@login_required
def cancel(session_id: int):
    """Cancel the active focus session safely."""
    work_session = get_user_session(current_user.id, session_id)
    if work_session is None:
        abort(404)

    ok, error = cancel_focus_session(work_session)
    if not ok:
        flash(error, "warning")
    else:
        flash(
            f"Focus session for '{work_session.task.title}' was cancelled.",
            "info",
        )
    return redirect(url_for("focus.index"))
