"""Core application routes (home redirect and protected dashboard shell)."""

from flask import Blueprint, redirect, render_template, url_for
from flask_login import current_user, login_required

from app.services.task_service import get_task_counts

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def home():
    """Send visitors to the dashboard if logged in, or to the login page."""
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    return redirect(url_for("auth.login"))


@main_bp.route("/dashboard")
@login_required
def dashboard():
    """Protected dashboard page scoped strictly to the logged-in user."""
    counts = get_task_counts(current_user.id)
    return render_template("dashboard/index.html", user=current_user, counts=counts)
