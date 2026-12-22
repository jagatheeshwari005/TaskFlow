"""Authentication and registration business logic."""

import re
from typing import Optional

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.user import User

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]{3,50}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD_LENGTH = 8


def normalize_email(email: str) -> str:
    """Trim whitespace and convert an email address to lowercase."""
    return (email or "").strip().lower()


def validate_registration(
    username: str,
    email: str,
    password: str,
    confirm_password: str,
) -> list[str]:
    """Validate registration fields and return a list of error messages."""
    errors: list[str] = []
    clean_username = (username or "").strip()
    clean_email = normalize_email(email)

    if not clean_username:
        errors.append("Username is required.")
    elif not USERNAME_PATTERN.match(clean_username):
        errors.append(
            "Username must be 3 to 50 characters and contain only letters, "
            "numbers, underscores, or hyphens."
        )

    if not clean_email:
        errors.append("Email address is required.")
    elif len(clean_email) > 120 or not EMAIL_PATTERN.match(clean_email):
        errors.append("Please enter a valid email address.")

    if not password:
        errors.append("Password is required.")
    elif len(password) < MIN_PASSWORD_LENGTH:
        errors.append(
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters long."
        )

    if password != confirm_password:
        errors.append("Passwords do not match.")

    return errors


def register_user(
    username: str,
    email: str,
    password: str,
    confirm_password: str,
) -> tuple[Optional[User], list[str]]:
    """Create a new User if inputs are valid and unique.

    Returns a tuple of (user, errors). When registration succeeds, errors is empty.
    """
    errors = validate_registration(username, email, password, confirm_password)
    if errors:
        return None, errors

    clean_username = username.strip()
    clean_email = normalize_email(email)

    # Check for existing accounts (case-insensitive username match)
    existing_username = (
        db.session.query(User)
        .filter(func.lower(User.username) == clean_username.lower())
        .first()
    )
    if existing_username:
        errors.append("That username is already taken.")

    existing_email = db.session.query(User).filter_by(email=clean_email).first()
    if existing_email:
        errors.append("An account with that email already exists.")

    if errors:
        return None, errors

    user = User(username=clean_username, email=clean_email)
    user.set_password(password)

    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return None, ["An account with that username or email already exists."]

    return user, []


def authenticate_user(identifier: str, password: str) -> Optional[User]:
    """Verify user credentials by email or username.

    Returns the matching User on success, or None on failure.
    """
    clean_identifier = (identifier or "").strip()
    if not clean_identifier or not password:
        return None

    user = (
        db.session.query(User)
        .filter(
            (User.email == clean_identifier.lower())
            | (func.lower(User.username) == clean_identifier.lower())
        )
        .first()
    )

    if user is None or not user.check_password(password):
        return None

    return user
