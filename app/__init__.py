"""Application factory for TaskFlow."""

import os

from flask import Flask

from app.config import Config
from app.extensions import csrf, db, login_manager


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
    from app.models import User  # noqa: F401

    @login_manager.user_loader
    def load_user(user_id):
        """Reload a logged-in User object from the session's stored ID."""
        if user_id is None:
            return None
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    # Register route blueprints
    from app.routes.auth import auth_bp
    from app.routes.main import main_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)

    # Ensure database tables exist when the app starts
    with app.app_context():
        db.create_all()

    return app
