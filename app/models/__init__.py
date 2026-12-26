"""Database models package.

Import models here so SQLAlchemy discovers all tables when create_all() runs.
"""

from app.models.notification import Notification, NotificationSettings
from app.models.task import Task
from app.models.user import User
from app.models.work_session import WorkSession

__all__ = ["User", "Task", "WorkSession", "Notification", "NotificationSettings"]
