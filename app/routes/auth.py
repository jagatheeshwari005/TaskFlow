"""Authentication routes: registration, login, and logout."""

from urllib.parse import urlparse

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app.services.auth_service import authenticate_user, register_user

auth_bp = Blueprint("auth", __name__)


def _is_safe_redirect(target: str) -> bool:
    """Allow redirects only to relative paths inside this application."""
    if not target:
        return False
    parsed = urlparse(target)
    return parsed.scheme == "" and parsed.netloc == "" and target.startswith("/") and not target.startswith("//")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Handle new user registration."""
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "")
        email = request.form.get("email", "")
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        user, errors = register_user(username, email, password, confirm_password)
        if errors:
            for error in errors:
                flash(error, "danger")
            return render_template(
                "auth/register.html",
                username=username.strip(),
                email=email.strip(),
            )

        login_user(user)
        flash(f"Welcome to TaskFlow, {user.username}! Your account is ready.", "success")
        return redirect(url_for("main.dashboard"))

    return render_template("auth/register.html")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Handle user sign-in using session-based authentication."""
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))

    if request.method == "POST":
        identifier = request.form.get("identifier", "")
        password = request.form.get("password", "")
        remember = request.form.get("remember") == "on"

        user = authenticate_user(identifier, password)
        if user is None:
            flash("Invalid email/username or password.", "danger")
            return render_template(
                "auth/login.html",
                identifier=identifier.strip(),
            )

        login_user(user, remember=remember)
        flash(f"Welcome back, {user.username}!", "success")

        next_page = request.args.get("next", "")
        if _is_safe_redirect(next_page):
            return redirect(next_page)
        return redirect(url_for("main.dashboard"))

    return render_template("auth/login.html")


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    """Log the current user out and clear their session."""
    logout_user()
    flash("You have been logged out safely.", "info")
    return redirect(url_for("auth.login"))
