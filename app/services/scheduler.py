"""Lightweight background deadline reminder scheduler for local development.

Important deployment note:
- In local dev (`python run.py`), a single daemon thread runs inside the Flask
  reloader child process (guarded against double-start).
- In multi-worker production (e.g., Gunicorn with 4 workers), set
  REMINDER_SCHEDULER_ENABLED=false and trigger `flask run-reminders` every minute
  via cron, systemd timer, or Windows Task Scheduler instead.
"""

import logging
import os
import threading

logger = logging.getLogger(__name__)

_scheduler_lock = threading.Lock()
_scheduler_started = False
_stop_event = threading.Event()


def _should_start_in_this_process(app) -> bool:
    """Prevent duplicate scheduler threads in tests or Flask debug parent watcher."""
    if not app.config.get("REMINDER_SCHEDULER_ENABLED", False):
        return False
    if app.config.get("TESTING", False):
        return False
    # When Flask runs with debug=True, Werkzeug spawns a watcher parent process
    # and a child process with WERKZEUG_RUN_MAIN='true'. Only run in the child.
    if os.environ.get("FLASK_DEBUG", "").lower() == "true" and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        return False
    return True


def start_reminder_scheduler(app) -> bool:
    """Start the background reminder loop once per process. Returns True if started."""
    global _scheduler_started

    if not _should_start_in_this_process(app):
        return False

    with _scheduler_lock:
        if _scheduler_started:
            return False
        _scheduler_started = True
        _stop_event.clear()

        interval = max(15, int(app.config.get("REMINDER_POLL_INTERVAL_SECONDS", 60)))

        def _loop():
            from app.services.notification_service import generate_deadline_reminders

            # Run once immediately on startup, then every `interval` seconds.
            while not _stop_event.is_set():
                try:
                    with app.app_context():
                        created = generate_deadline_reminders()
                        if created:
                            logger.info("Created %d deadline notification(s).", created)
                except Exception:
                    logger.exception("Error while running deadline reminder job.")
                _stop_event.wait(interval)

        thread = threading.Thread(
            target=_loop,
            name="taskflow-reminder-scheduler",
            daemon=True,
        )
        thread.start()
        return True
