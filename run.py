"""Entry point for running the TaskFlow Flask application."""

import os

from app import create_app
from app.services.scheduler import start_reminder_scheduler

app = create_app()

if __name__ == "__main__":
    debug = os.getenv("FLASK_DEBUG", "false").lower() == "true"
    os.environ["FLASK_DEBUG"] = "true" if debug else "false"
    # Starts once inside the active Flask process (skips Werkzeug reloader parent).
    start_reminder_scheduler(app)
    app.run(host="127.0.0.1", port=5000, debug=debug)
