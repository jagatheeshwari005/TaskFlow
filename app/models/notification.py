"""Notification and NotificationSettings models for Module 6."""

from sqlalchemy import CheckConstraint

from app.extensions import db
from app.models.work_session import utc_now_naive

NOTIFICATION_TYPES = (
    "Upcoming Deadline",
    "Overdue Task",
    "Task Reminder",
    "System Notification",
)

REMINDER_INTERVAL_CHOICES = (5, 10, 15, 30, 60, 120, 1440)


class Notification(db.Model):
    """Stores an in-app (and eligible desktop) notification for one user."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            "notification_type IN ('Upcoming Deadline', 'Overdue Task', 'Task Reminder', 'System Notification')",
            name="ck_notifications_type_valid",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    task_id = db.Column(
        db.Integer,
        db.ForeignKey("tasks.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title = db.Column(db.String(140), nullable=False)
    message = db.Column(db.Text, nullable=False)
    notification_type = db.Column(
        db.String(30), nullable=False, default="Task Reminder"
    )
    # Unique key prevents duplicate reminders for the same task+deadline+kind.
    dedup_key = db.Column(db.String(180), unique=True, nullable=True, index=True)
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now_naive)
    read_at = db.Column(db.DateTime, nullable=True)

    owner = db.relationship("User", back_populates="notifications")
    task = db.relationship("Task", back_populates="notifications")

    def to_dict(self) -> dict:
        """Serialize safe notification metadata for the live header polling API."""
        return {
            "id": self.id,
            "task_id": self.task_id,
            "title": self.title,
            "message": self.message,
            "notification_type": self.notification_type,
            "is_read": self.is_read,
            "created_at": self.created_at.strftime("%b %d, %Y · %I:%M %p") + " UTC",
            "created_iso": self.created_at.isoformat() + "Z",
        }

    def __repr__(self) -> str:
        return (
            f"<Notification id={self.id} user_id={self.user_id} "
            f"type={self.notification_type!r} is_read={self.is_read}>"
        )


class NotificationSettings(db.Model):
    """Per-user preferences controlling in-app, desktop, and deadline reminders."""

    __tablename__ = "notification_settings"
    __table_args__ = (
        CheckConstraint(
            "reminder_minutes_before >= 1 AND reminder_minutes_before <= 1440",
            name="ck_notification_settings_minutes_range",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    in_app_enabled = db.Column(db.Boolean, nullable=False, default=True)
    desktop_enabled = db.Column(db.Boolean, nullable=False, default=False)
    upcoming_deadline_enabled = db.Column(db.Boolean, nullable=False, default=True)
    overdue_reminder_enabled = db.Column(db.Boolean, nullable=False, default=True)
    reminder_minutes_before = db.Column(db.Integer, nullable=False, default=30)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now_naive)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utc_now_naive, onupdate=utc_now_naive
    )

    owner = db.relationship("User", back_populates="notification_settings")

    def __repr__(self) -> str:
        return f"<NotificationSettings user_id={self.user_id} minutes={self.reminder_minutes_before}>"
