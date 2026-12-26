"""User model for authentication and per-user data isolation."""

from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db


def utc_now():
    """Return the current UTC timestamp."""
    return datetime.now(timezone.utc)


class User(UserMixin, db.Model):
    """Represents a registered TaskFlow account."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    # One User can own multiple Task records.
    tasks = db.relationship(
        "Task",
        back_populates="owner",
        cascade="all, delete-orphan",
    )

    # One User can own multiple Focus Mode WorkSession records.
    work_sessions = db.relationship(
        "WorkSession",
        back_populates="owner",
        cascade="all, delete-orphan",
    )

    # One User can have multiple Notifications and one NotificationSettings row.
    notifications = db.relationship(
        "Notification",
        back_populates="owner",
        cascade="all, delete-orphan",
    )
    notification_settings = db.relationship(
        "NotificationSettings",
        back_populates="owner",
        uselist=False,
        cascade="all, delete-orphan",
    )

    def set_password(self, raw_password: str) -> None:
        """Hash and store the user's password securely (never store plain text)."""
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        """Verify a plain-text password attempt against the stored hash."""
        return check_password_hash(self.password_hash, raw_password)

    def __repr__(self) -> str:
        return f"<User id={self.id} username={self.username!r}>"
