"""Database models package.

Import models here so SQLAlchemy discovers all tables when create_all() runs.
"""

from app.models.task import Task
from app.models.user import User

__all__ = ["User", "Task"]
