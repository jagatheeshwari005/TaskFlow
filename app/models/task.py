"""Task model linked to an authenticated User owner."""

from datetime import datetime

from sqlalchemy import CheckConstraint

from app.extensions import db
from app.models.user import utc_now

IMPORTANCE_LEVELS = ("High", "Medium", "Low")
TASK_STATUSES = ("Pending", "In Progress", "Completed")
PRIORITY_LEVELS = ("High", "Medium", "Low")
SUGGESTED_CATEGORIES = ("Work", "Study", "Personal", "Health", "Errands", "General")


class Task(db.Model):
    """Represents a single task owned by one TaskFlow user."""

    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint(
            "importance IN ('High', 'Medium', 'Low')",
            name="ck_tasks_importance_valid",
        ),
        CheckConstraint(
            "status IN ('Pending', 'In Progress', 'Completed')",
            name="ck_tasks_status_valid",
        ),
        CheckConstraint(
            "estimated_duration IS NULL OR estimated_duration > 0",
            name="ck_tasks_duration_positive",
        ),
        CheckConstraint(
            "suggested_priority IN ('High', 'Medium', 'Low')",
            name="ck_tasks_suggested_priority_valid",
        ),
        CheckConstraint(
            "manual_priority_override IS NULL OR manual_priority_override IN ('High', 'Medium', 'Low')",
            name="ck_tasks_manual_priority_valid",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=True, default="")
    category = db.Column(db.String(50), nullable=False, default="General")
    # Stored as naive local wall-clock datetime to match HTML datetime-local input.
    deadline = db.Column(db.DateTime, nullable=True, index=True)
    importance = db.Column(db.String(10), nullable=False, default="Medium")
    estimated_duration = db.Column(db.Integer, nullable=True)  # minutes
    status = db.Column(db.String(20), nullable=False, default="Pending", index=True)

    # Module 3: Rule-based priority engine fields
    suggested_priority = db.Column(
        db.String(10), nullable=False, default="Medium", server_default="Medium"
    )
    manual_priority_override = db.Column(db.String(10), nullable=True)
    priority_score = db.Column(db.Integer, nullable=False, default=0, server_default="0")

    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    # Many tasks belong to one User.
    owner = db.relationship("User", back_populates="tasks")

    # One Task can have multiple Focus Mode work sessions.
    work_sessions = db.relationship(
        "WorkSession",
        back_populates="task",
        cascade="all, delete-orphan",
    )

    # One Task can generate multiple Notifications (SET NULL on task delete keeps history).
    notifications = db.relationship(
        "Notification",
        back_populates="task",
        passive_deletes=True,
    )

    @property
    def is_overdue(self) -> bool:
        """Return True when the deadline has passed and the task is not completed."""
        return bool(
            self.deadline is not None
            and self.status != "Completed"
            and self.deadline < datetime.now()
        )

    @property
    def is_active_priority(self) -> bool:
        """Completed tasks are no longer treated as active priorities."""
        return self.status != "Completed"

    @property
    def is_priority_overridden(self) -> bool:
        """Return True when the user manually overrode the suggested priority."""
        return self.manual_priority_override is not None

    @property
    def effective_priority(self) -> str:
        """Priority actually used by TaskFlow (manual override wins over suggestion)."""
        return self.manual_priority_override or self.suggested_priority

    @property
    def deadline_for_input(self) -> str:
        """Format deadline for an HTML <input type='datetime-local'> value."""
        if self.deadline is None:
            return ""
        return self.deadline.strftime("%Y-%m-%dT%H:%M")

    @property
    def formatted_duration(self) -> str:
        """Return a human-friendly duration label such as '45 min' or '1h 30m'."""
        if not self.estimated_duration:
            return "—"
        hours, minutes = divmod(self.estimated_duration, 60)
        if hours and minutes:
            return f"{hours}h {minutes}m"
        if hours:
            return f"{hours}h"
        return f"{minutes} min"

    def __repr__(self) -> str:
        return f"<Task id={self.id} user_id={self.user_id} title={self.title!r}>"
