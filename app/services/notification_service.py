"""Business logic for Module 6: Notifications, preferences, and deadline reminders.

Architecture note:
- Uses SQLAlchemy + a unique `dedup_key` (kind:task_id:deadline) so duplicate
  reminders can never be created for the same task deadline.
- In-app and active-tab browser Desktop Notifications work today.
- Structured so future background Web Push (Service Worker + push subscriptions)
  can hook directly into `create_notification()` without rewriting reminder rules.
"""

from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.notification import (
    REMINDER_INTERVAL_CHOICES,
    Notification,
    NotificationSettings,
)
from app.models.task import Task
from app.models.work_session import utc_now_naive
from app.services.priority_service import get_effective_priority


def _to_naive_local(dt: Optional[datetime]) -> datetime:
    """Return naive local wall-clock time to match Task.deadline safely."""
    if dt is None:
        return datetime.now()
    if dt.tzinfo is not None:
        return dt.astimezone().replace(tzinfo=None)
    return dt


def build_dedup_key(kind: str, task_id: int, deadline: datetime) -> str:
    """Build a deterministic deduplication key tied to one task deadline."""
    stamp = deadline.strftime("%Y-%m-%dT%H:%M")
    return f"{kind}:{task_id}:{stamp}"


def get_or_create_settings(user_id: int) -> NotificationSettings:
    """Fetch a user's NotificationSettings, creating defaults on first access."""
    settings = (
        db.session.query(NotificationSettings)
        .filter_by(user_id=user_id)
        .first()
    )
    if settings is not None:
        return settings

    settings = NotificationSettings(
        user_id=user_id,
        in_app_enabled=True,
        desktop_enabled=False,
        upcoming_deadline_enabled=True,
        overdue_reminder_enabled=True,
        reminder_minutes_before=30,
    )
    db.session.add(settings)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        settings = (
            db.session.query(NotificationSettings)
            .filter_by(user_id=user_id)
            .first()
        )
    return settings


def update_notification_settings(
    user_id: int,
    *,
    in_app_enabled: bool,
    desktop_enabled: bool,
    upcoming_deadline_enabled: bool,
    overdue_reminder_enabled: bool,
    raw_minutes: str,
) -> tuple[Optional[NotificationSettings], Optional[str]]:
    """Validate and save notification preferences for user_id."""
    try:
        minutes = int((raw_minutes or "").strip())
    except ValueError:
        return None, "Reminder time must be a whole number of minutes."

    if minutes not in REMINDER_INTERVAL_CHOICES:
        return None, "Please select a valid reminder interval from the list."

    settings = get_or_create_settings(user_id)
    settings.in_app_enabled = bool(in_app_enabled)
    settings.desktop_enabled = bool(desktop_enabled)
    settings.upcoming_deadline_enabled = bool(upcoming_deadline_enabled)
    settings.overdue_reminder_enabled = bool(overdue_reminder_enabled)
    settings.reminder_minutes_before = minutes
    settings.updated_at = utc_now_naive()
    db.session.commit()
    return settings, None


def create_notification(
    user_id: int,
    *,
    title: str,
    message: str,
    notification_type: str = "Task Reminder",
    task_id: Optional[int] = None,
    dedup_key: Optional[str] = None,
) -> Optional[Notification]:
    """Create a notification if dedup_key does not already exist.

    Returns the created Notification, or None when skipped as a duplicate.
    """
    if dedup_key is not None:
        exists = (
            db.session.query(Notification.id)
            .filter_by(dedup_key=dedup_key)
            .first()
        )
        if exists is not None:
            return None

    notification = Notification(
        user_id=user_id,
        task_id=task_id,
        title=title[:140],
        message=message,
        notification_type=notification_type,
        dedup_key=dedup_key,
        is_read=False,
        created_at=utc_now_naive(),
    )
    db.session.add(notification)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return None
    return notification


def generate_deadline_reminders(
    *,
    now: Optional[datetime] = None,
    user_id: Optional[int] = None,
) -> int:
    """Scan active tasks with deadlines and create due upcoming/overdue notifications.

    Pass `user_id` to scope checks to one user, or omit to check all users
    (used by the background scheduler and CLI worker).
    Returns the number of newly created notifications.
    """
    current_local = _to_naive_local(now)

    query = db.session.query(Task).filter(
        Task.status != "Completed",
        Task.deadline.is_not(None),
    )
    if user_id is not None:
        query = query.filter(Task.user_id == user_id)

    tasks = query.all()
    if not tasks:
        return 0

    settings_cache: dict[int, NotificationSettings] = {}
    created_count = 0

    for task in tasks:
        settings = settings_cache.get(task.user_id)
        if settings is None:
            settings = get_or_create_settings(task.user_id)
            settings_cache[task.user_id] = settings

        # Skip if the user disabled both in-app and desktop notifications.
        if not settings.in_app_enabled and not settings.desktop_enabled:
            continue

        effective_priority = get_effective_priority(task)
        priority_prefix = "[High Priority] " if effective_priority == "High" else ""
        priority_note = (
            f" (Effective priority: {effective_priority}"
            + (", manual override)" if task.manual_priority_override else ")")
        )

        # Case 1: Overdue task reminder
        if task.deadline < current_local:
            if not settings.overdue_reminder_enabled:
                continue

            dedup_key = build_dedup_key("overdue", task.id, task.deadline)
            deadline_label = task.deadline.strftime("%b %d, %Y at %I:%M %p")
            notif = create_notification(
                user_id=task.user_id,
                task_id=task.id,
                title=f"{priority_prefix}Overdue: {task.title}",
                message=(
                    f"'{task.title}' passed its deadline ({deadline_label})."
                    f"{priority_note}"
                ),
                notification_type="Overdue Task",
                dedup_key=dedup_key,
            )
            if notif is not None:
                created_count += 1
            continue

        # Case 2: Upcoming deadline reminder inside user's configured window
        if not settings.upcoming_deadline_enabled:
            continue

        window = timedelta(minutes=settings.reminder_minutes_before)
        time_left = task.deadline - current_local
        if time_left <= window:
            minutes_left = max(1, int(time_left.total_seconds() // 60))
            dedup_key = build_dedup_key("upcoming", task.id, task.deadline)
            deadline_label = task.deadline.strftime("%b %d at %I:%M %p")
            notif = create_notification(
                user_id=task.user_id,
                task_id=task.id,
                title=f"{priority_prefix}Upcoming deadline: {task.title}",
                message=(
                    f"'{task.title}' is due in about {minutes_left} min ({deadline_label})."
                    f"{priority_note}"
                ),
                notification_type="Upcoming Deadline",
                dedup_key=dedup_key,
            )
            if notif is not None:
                created_count += 1

    return created_count


def get_user_notifications(
    user_id: int,
    *,
    limit: Optional[int] = None,
    unread_only: bool = False,
) -> list[Notification]:
    """Return notifications owned strictly by user_id, newest first."""
    query = db.session.query(Notification).filter(Notification.user_id == user_id)
    if unread_only:
        query = query.filter(Notification.is_read.is_(False))
    query = query.order_by(Notification.created_at.desc(), Notification.id.desc())
    if limit is not None:
        query = query.limit(limit)
    return query.all()


def get_unread_count(user_id: int) -> int:
    """Return the count of unread notifications for user_id."""
    return (
        db.session.query(Notification)
        .filter(Notification.user_id == user_id, Notification.is_read.is_(False))
        .count()
    )


def get_user_notification(user_id: int, notification_id: int) -> Optional[Notification]:
    """Fetch a single Notification ONLY if it belongs to user_id."""
    return (
        db.session.query(Notification)
        .filter(Notification.id == notification_id, Notification.user_id == user_id)
        .first()
    )


def mark_notification_read(notification: Notification) -> None:
    """Mark one notification as read with a UTC timestamp."""
    if not notification.is_read:
        notification.is_read = True
        notification.read_at = utc_now_naive()
        db.session.commit()


def mark_all_notifications_read(user_id: int) -> int:
    """Mark every unread notification for user_id as read. Returns updated count."""
    now = utc_now_naive()
    updated = (
        db.session.query(Notification)
        .filter(Notification.user_id == user_id, Notification.is_read.is_(False))
        .update({"is_read": True, "read_at": now}, synchronize_session=False)
    )
    db.session.commit()
    return int(updated)


def delete_notification(notification: Notification) -> None:
    """Delete one notification record."""
    db.session.delete(notification)
    db.session.commit()


def get_header_notification_context(user_id: int) -> dict:
    """Return compact notification state for the global header bell and JS poller."""
    settings = get_or_create_settings(user_id)
    if not settings.in_app_enabled:
        return {
            "header_unread_count": 0,
            "header_notifications": [],
            "notification_settings": settings,
        }
    return {
        "header_unread_count": get_unread_count(user_id),
        "header_notifications": get_user_notifications(user_id, limit=5),
        "notification_settings": settings,
    }
