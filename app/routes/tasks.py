"""Task Management routes: list, filter, create, edit, and delete."""

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.models.task import IMPORTANCE_LEVELS, SUGGESTED_CATEGORIES, TASK_STATUSES
from app.services.task_service import (
    create_task,
    default_form_values,
    delete_task,
    get_task_counts,
    get_user_task,
    list_tasks_for_user,
    task_to_form_values,
    update_task,
)

tasks_bp = Blueprint("tasks", __name__, url_prefix="/tasks")


@tasks_bp.route("/")
@login_required
def list_tasks():
    """Display the logged-in user's tasks with optional status/overdue filtering."""
    requested_filter = request.args.get("filter", "all")
    tasks, active_filter = list_tasks_for_user(current_user.id, requested_filter)
    counts = get_task_counts(current_user.id)

    return render_template(
        "tasks/index.html",
        tasks=tasks,
        active_filter=active_filter,
        counts=counts,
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
                    suggested_categories=SUGGESTED_CATEGORIES,
                ),
                400,
            )

        flash(f"Task '{task.title}' added successfully.", "success")
        return redirect(url_for("tasks.list_tasks"))

    return render_template(
        "tasks/create.html",
        form_values=default_form_values(),
        importance_levels=IMPORTANCE_LEVELS,
        task_statuses=TASK_STATUSES,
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

    if request.method == "POST":
        updated_task, errors, form_values = update_task(task, request.form)
        if errors:
            for error in errors:
                flash(error, "danger")
            return (
                render_template(
                    "tasks/edit.html",
                    task=task,
                    form_values=form_values,
                    importance_levels=IMPORTANCE_LEVELS,
                    task_statuses=TASK_STATUSES,
                    suggested_categories=SUGGESTED_CATEGORIES,
                ),
                400,
            )

        flash(f"Task '{updated_task.title}' updated.", "success")
        return redirect(url_for("tasks.list_tasks"))

    return render_template(
        "tasks/edit.html",
        task=task,
        form_values=task_to_form_values(task),
        importance_levels=IMPORTANCE_LEVELS,
        task_statuses=TASK_STATUSES,
        suggested_categories=SUGGESTED_CATEGORIES,
    )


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
