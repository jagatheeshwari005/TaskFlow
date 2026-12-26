"""Application factory for TaskFlow."""

import os
import sqlite3

from flask import Flask
from sqlalchemy import event, inspect, text
from sqlalchemy.engine import Engine

from app.config import Config
from app.extensions import csrf, db, login_manager


@event.listens_for(Engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
    """Ensure SQLite enforces foreign key constraints on every connection."""
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def _ensure_priority_columns() -> None:
    """Safely add Module 3 priority columns to an existing tasks table.

    This preserves all existing users and tasks without resetting SQLite.
    """
    inspector = inspect(db.engine)
    if "tasks" not in inspector.get_table_names():
        return

    existing_columns = {col["name"] for col in inspector.get_columns("tasks")}
    added_any = False

    migrations = {
        "suggested_priority": "VARCHAR(10) NOT NULL DEFAULT 'Medium'",
        "manual_priority_override": "VARCHAR(10)",
        "priority_score": "INTEGER NOT NULL DEFAULT 0",
    }

    for col_name, col_def in migrations.items():
        if col_name not in existing_columns:
            db.session.execute(text(f"ALTER TABLE tasks ADD COLUMN {col_name} {col_def}"))
            added_any = True

    if added_any:
        db.session.commit()
        from app.models.task import Task
        from app.services.priority_service import apply_priority_to_task

        for task in db.session.query(Task).all():
            apply_priority_to_task(task)
        db.session.commit()


def create_app(config_class=Config):
    """Create and configure a Flask application instance."""
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)

    # Ensure the instance folder exists for the SQLite database file.
    os.makedirs(app.instance_path, exist_ok=True)

    # Bind extensions to this app instance
    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    # Import models so SQLAlchemy registers tables and Flask-Login user loader
    from app.models import Task, User, WorkSession  # noqa: F401

    @login_manager.user_loader
    def load_user(user_id):
        """Reload a logged-in User object from the session's stored ID."""
        if user_id is None:
            return None
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    # Expose whether the logged-in user has an active focus session for the sidebar badge.
    @app.context_processor
    def inject_sidebar_state():
        from flask_login import current_user

        if current_user.is_authenticated:
            from app.services.focus_service import get_active_session_for_user

            return {"sidebar_active_focus": get_active_session_for_user(current_user.id)}
        return {"sidebar_active_focus": None}

    # Register route blueprints
    from app.routes.auth import auth_bp
    from app.routes.focus import focus_bp
    from app.routes.main import main_bp
    from app.routes.tasks import tasks_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(tasks_bp)
    app.register_blueprint(focus_bp)

    # Safely create any missing tables and migrate new columns without deleting data.
    with app.app_context():
        db.create_all()
        _ensure_priority_columns()

    return app
