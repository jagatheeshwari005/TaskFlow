"""Task model linked to an authenticated User owner."""

from datetime import datetime

from sqlalchemy import CheckConstraint

from app.extensions import db
from app.models.user import utc_now

IMPORTANCE_LEVELS = ("High", "Medium", "Low")
TASK_STATUSES = ("Pending", "In Progress", "Completed")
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
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    # Many tasks belong to one User.
    owner = db.relationship("User", back_populates="tasks")

    @property
    def is_overdue(self) -> bool:
        """Return True when the deadline has passed and the task is not completed."""
        return bool(
            self.deadline is not None
            and self.status != "Completed"
            and self.deadline < datetime.now()
        )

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
