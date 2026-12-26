"""Task Management routes: list, filter, create, edit, override priority, and delete."""

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.models.task import (
    IMPORTANCE_LEVELS,
    PRIORITY_LEVELS,
    SUGGESTED_CATEGORIES,
    TASK_STATUSES,
)
from app.services.focus_service import format_duration_human, get_task_focus_seconds_map
from app.services.task_service import (
    create_task,
    default_form_values,
    delete_task,
    get_task_counts,
    get_task_priority_details,
    get_user_task,
    list_tasks_for_user,
    set_task_priority_override,
    task_to_form_values,
    update_task,
)

tasks_bp = Blueprint("tasks", __name__, url_prefix="/tasks")


@tasks_bp.route("/")
@login_required
def list_tasks():
    """Display the logged-in user's tasks with calculated priority and filters."""
    requested_filter = request.args.get("filter", "all")
    tasks, active_filter, priority_map = list_tasks_for_user(
        current_user.id, requested_filter
    )
    counts = get_task_counts(current_user.id)
    focus_map = get_task_focus_seconds_map(current_user.id)

    return render_template(
        "tasks/index.html",
        tasks=tasks,
        active_filter=active_filter,
        counts=counts,
        priority_map=priority_map,
        priority_levels=PRIORITY_LEVELS,
        focus_map=focus_map,
        format_duration_human=format_duration_human,
    )


@tasks_bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    """Display and process the Add Task form."""
    if request.method == "POST":
        task, errors, form_values = create_task(current_user.id, request.form)
        if errors:
            for error in errors:
                flash(error, "danger")
            return (
                render_template(
                    "tasks/create.html",
                    form_values=form_values,
                    importance_levels=IMPORTANCE_LEVELS,
                    task_statuses=TASK_STATUSES,
                    priority_levels=PRIORITY_LEVELS,
                    suggested_categories=SUGGESTED_CATEGORIES,
                ),
                400,
            )

        flash(
            f"Task '{task.title}' added (Suggested priority: {task.suggested_priority}).",
            "success",
        )
        return redirect(url_for("tasks.list_tasks"))

    return render_template(
        "tasks/create.html",
        form_values=default_form_values(),
        importance_levels=IMPORTANCE_LEVELS,
        task_statuses=TASK_STATUSES,
        priority_levels=PRIORITY_LEVELS,
        suggested_categories=SUGGESTED_CATEGORIES,
    )


@tasks_bp.route("/<int:task_id>/edit", methods=["GET", "POST"])
@login_required
def edit(task_id: int):
    """Display and process the Edit Task form for a task owned by the current user."""
    task = get_user_task(current_user.id, task_id)
    if task is None:
        # Return 404 for both missing IDs and tasks owned by other users
        # so attackers cannot probe which task IDs exist.
        abort(404)

    priority_result = get_task_priority_details(task)

    if request.method == "POST":
        updated_task, errors, form_values = update_task(task, request.form)
        if errors:
            for error in errors:
                flash(error, "danger")
            return (
                render_template(
                    "tasks/edit.html",
                    task=task,
                    priority_result=priority_result,
                    form_values=form_values,
                    importance_levels=IMPORTANCE_LEVELS,
                    task_statuses=TASK_STATUSES,
                    priority_levels=PRIORITY_LEVELS,
                    suggested_categories=SUGGESTED_CATEGORIES,
                ),
                400,
            )

        flash(f"Task '{updated_task.title}' updated.", "success")
        return redirect(url_for("tasks.list_tasks"))

    return render_template(
        "tasks/edit.html",
        task=task,
        priority_result=priority_result,
        form_values=task_to_form_values(task),
        importance_levels=IMPORTANCE_LEVELS,
        task_statuses=TASK_STATUSES,
        priority_levels=PRIORITY_LEVELS,
        suggested_categories=SUGGESTED_CATEGORIES,
    )


@tasks_bp.route("/<int:task_id>/priority", methods=["POST"])
@login_required
def update_priority(task_id: int):
    """Manually override a task's priority or reset it to automatic."""
    task = get_user_task(current_user.id, task_id)
    if task is None:
        abort(404)

    raw_override = request.form.get("priority_override", "")
    active_filter = request.form.get("filter", "all")

    ok, error = set_task_priority_override(task, raw_override)
    if not ok:
        flash(error, "danger")
        return redirect(url_for("tasks.list_tasks", filter=active_filter))

    if task.manual_priority_override is None:
        flash(
            f"Priority for '{task.title}' reset to automatic ({task.suggested_priority}).",
            "info",
        )
    else:
        flash(
            f"Priority for '{task.title}' manually set to {task.manual_priority_override} "
            f"(Suggested remains {task.suggested_priority}).",
            "success",
        )
    return redirect(url_for("tasks.list_tasks", filter=active_filter))


@tasks_bp.route("/<int:task_id>/delete", methods=["POST"])
@login_required
def delete(task_id: int):
    """Delete a task owned by the current user."""
    task = get_user_task(current_user.id, task_id)
    if task is None:
        abort(404)

    title = task.title
    delete_task(task)
    flash(f"Task '{title}' was deleted.", "info")
    return redirect(url_for("tasks.list_tasks"))
