"""Notification Center, Settings preferences, and live polling API routes."""

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.models.notification import REMINDER_INTERVAL_CHOICES
from app.services.notification_service import (
    delete_notification,
    get_or_create_settings,
    get_unread_count,
    get_user_notification,
    get_user_notifications,
    mark_all_notifications_read,
    mark_notification_read,
    update_notification_settings,
)
from app.services.task_service import get_user_task

notifications_bp = Blueprint("notifications", __name__)


def _safe_next_url(default_endpoint: str = "notifications.index") -> str:
    """Allow redirecting back only to safe internal relative paths."""
    next_url = (request.form.get("next") or request.args.get("next") or "").strip()
    if next_url.startswith("/") and not next_url.startswith("//"):
        return next_url
    return url_for(default_endpoint)


@notifications_bp.route("/notifications/")
@login_required
def index():
    """Display the user's Notification Center."""
    show_filter = (request.args.get("filter") or "all").strip().lower()
    unread_only = show_filter == "unread"
    notifications = get_user_notifications(current_user.id, unread_only=unread_only)
    unread_count = get_unread_count(current_user.id)
    settings = get_or_create_settings(current_user.id)

    return render_template(
        "notifications/index.html",
        notifications=notifications,
        unread_count=unread_count,
        active_filter="unread" if unread_only else "all",
        settings=settings,
    )


@notifications_bp.route("/notifications/<int:notification_id>/open")
@login_required
def open_notification(notification_id: int):
    """Mark a notification read and safely navigate to its linked task (if valid)."""
    notification = get_user_notification(current_user.id, notification_id)
    if notification is None:
        abort(404)

    mark_notification_read(notification)

    if notification.task_id is not None:
        task = get_user_task(current_user.id, notification.task_id)
        if task is not None:
            return redirect(url_for("tasks.edit", task_id=task.id))
        flash("The task linked to that notification no longer exists.", "info")
    elif notification.notification_type != "System Notification":
        flash("The task linked to that notification no longer exists.", "info")

    return redirect(url_for("notifications.index"))


@notifications_bp.route("/notifications/<int:notification_id>/read", methods=["POST"])
@login_required
def mark_read(notification_id: int):
    """Mark one notification as read."""
    notification = get_user_notification(current_user.id, notification_id)
    if notification is None:
        abort(404)

    mark_notification_read(notification)
    flash("Notification marked as read.", "info")
    return redirect(_safe_next_url("notifications.index"))


@notifications_bp.route("/notifications/read-all", methods=["POST"])
@login_required
def mark_all_read():
    """Mark all unread notifications for the current user as read."""
    updated = mark_all_notifications_read(current_user.id)
    if updated > 0:
        flash(f"Marked {updated} notification(s) as read.", "success")
    else:
        flash("No unread notifications to mark as read.", "info")
    return redirect(_safe_next_url("notifications.index"))


@notifications_bp.route("/notifications/<int:notification_id>/delete", methods=["POST"])
@login_required
def delete(notification_id: int):
    """Delete a notification belonging to the current user."""
    notification = get_user_notification(current_user.id, notification_id)
    if notification is None:
        abort(404)

    delete_notification(notification)
    flash("Notification deleted.", "info")
    return redirect(_safe_next_url("notifications.index"))


@notifications_bp.route("/notifications/api/poll")
@login_required
def api_poll():
    """Return live unread count and recent notifications for header & desktop alerts."""
    settings = get_or_create_settings(current_user.id)
    unread_count = get_unread_count(current_user.id) if settings.in_app_enabled else 0
    recent = (
        get_user_notifications(current_user.id, limit=5)
        if settings.in_app_enabled
        else []
    )
    desktop_candidates = (
        get_user_notifications(current_user.id, limit=5, unread_only=True)
        if settings.desktop_enabled
        else []
    )

    return jsonify(
        {
            "user_id": current_user.id,
            "in_app_enabled": settings.in_app_enabled,
            "desktop_enabled": settings.desktop_enabled,
            "unread_count": unread_count,
            "recent": [
                {
                    **n.to_dict(),
                    "open_url": url_for("notifications.open_notification", notification_id=n.id),
                }
                for n in recent
            ],
            "desktop_candidates": [
                {
                    **n.to_dict(),
                    "open_url": url_for("notifications.open_notification", notification_id=n.id),
                }
                for n in desktop_candidates
            ],
        }
    )


@notifications_bp.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    """View and update notification preferences."""
    if request.method == "POST":
        _, error = update_notification_settings(
            current_user.id,
            in_app_enabled=request.form.get("in_app_enabled") == "on",
            desktop_enabled=request.form.get("desktop_enabled") == "on",
            upcoming_deadline_enabled=request.form.get("upcoming_deadline_enabled") == "on",
            overdue_reminder_enabled=request.form.get("overdue_reminder_enabled") == "on",
            raw_minutes=request.form.get("reminder_minutes_before", "30"),
        )
        if error:
            flash(error, "danger")
            return (
                render_template(
                    "settings/index.html",
                    settings=get_or_create_settings(current_user.id),
                    interval_choices=REMINDER_INTERVAL_CHOICES,
                ),
                400,
            )

        flash("Notification preferences saved.", "success")
        return redirect(url_for("notifications.settings"))

    current_settings = get_or_create_settings(current_user.id)
    return render_template(
        "settings/index.html",
        settings=current_settings,
        interval_choices=REMINDER_INTERVAL_CHOICES,
    )
