"""WorkSession model for Focus Mode time tracking."""

from datetime import datetime, timezone

from sqlalchemy import CheckConstraint

from app.extensions import db

SESSION_STATUSES = ("Running", "Paused", "Completed", "Cancelled")
ACTIVE_SESSION_STATUSES = ("Running", "Paused")


def utc_now_naive() -> datetime:
    """Return current UTC time without tzinfo so SQLite arithmetic is always consistent."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class WorkSession(db.Model):
    """Tracks one focus session tied to a single User and Task.

    Time-tracking design (supports unlimited pause/resume cycles):
    - `accumulated_seconds` holds total worked seconds from all *finished* running segments.
    - `resumed_at` holds the UTC timestamp when the *current* running segment began
      (set equal to `started_at` on start, updated on each resume, cleared on pause/end).
    - While status == 'Running', true elapsed time is:
        accumulated_seconds + max(0, now - resumed_at)
    - While status == 'Paused', paused time is excluded and elapsed time stays frozen at
        accumulated_seconds.
    """

    __tablename__ = "work_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('Running', 'Paused', 'Completed', 'Cancelled')",
            name="ck_work_sessions_status_valid",
        ),
        CheckConstraint(
            "accumulated_seconds >= 0",
            name="ck_work_sessions_accumulated_non_negative",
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
        db.ForeignKey("tasks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    started_at = db.Column(db.DateTime, nullable=False, default=utc_now_naive)
    paused_at = db.Column(db.DateTime, nullable=True)
    resumed_at = db.Column(db.DateTime, nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)
    accumulated_seconds = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    status = db.Column(db.String(20), nullable=False, default="Running", index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now_naive)

    owner = db.relationship("User", back_populates="work_sessions")
    task = db.relationship("Task", back_populates="work_sessions")

    @property
    def is_active(self) -> bool:
        """Return True if the session is currently Running or Paused."""
        return self.status in ACTIVE_SESSION_STATUSES

    def __repr__(self) -> str:
        return (
            f"<WorkSession id={self.id} user_id={self.user_id} "
            f"task_id={self.task_id} status={self.status!r}>"
        )
