"""Business logic for Module 5: Focus Mode & WorkSession time tracking.

Server-side UTC timestamps are always the single source of truth for elapsed
time so refreshing the browser, switching tabs, or pausing never corrupts totals.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import func

from app.extensions import db
from app.models.task import Task
from app.models.work_session import ACTIVE_SESSION_STATUSES, WorkSession, utc_now_naive
from app.services.task_service import get_user_task


def format_duration_hms(total_seconds: int) -> str:
    """Format seconds as HH:MM:SS for the large Focus Mode timer display."""
    safe_seconds = max(0, int(total_seconds))
    hours, rem = divmod(safe_seconds, 3600)
    minutes, seconds = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def format_duration_human(total_seconds: int) -> str:
    """Format seconds into a concise readable string (e.g. '1h 12m', '25m 10s', '45s')."""
    safe_seconds = max(0, int(total_seconds))
    if safe_seconds == 0:
        return "0s"
    hours, rem = divmod(safe_seconds, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours and minutes:
        return f"{hours}h {minutes}m"
    if hours:
        return f"{hours}h"
    if minutes and seconds:
        return f"{minutes}m {seconds}s"
    if minutes:
        return f"{minutes}m"
    return f"{seconds}s"


def compute_elapsed_seconds(
    work_session: WorkSession, now: Optional[datetime] = None
) -> int:
    """Calculate actual worked seconds from server-side timestamps.

    Paused time is never counted because `resumed_at` is cleared on pause and
    reset to the new timestamp on resume.
    """
    total = max(0, int(work_session.accumulated_seconds or 0))
    if work_session.status == "Running" and work_session.resumed_at is not None:
        current_time = now or utc_now_naive()
        segment_seconds = int((current_time - work_session.resumed_at).total_seconds())
        total += max(0, segment_seconds)
    return total


def get_active_session_for_user(user_id: int) -> Optional[WorkSession]:
    """Return the user's single active (Running or Paused) session, if any."""
    return (
        db.session.query(WorkSession)
        .filter(
            WorkSession.user_id == user_id,
            WorkSession.status.in_(ACTIVE_SESSION_STATUSES),
        )
        .order_by(WorkSession.started_at.desc())
        .first()
    )


def get_user_session(user_id: int, session_id: int) -> Optional[WorkSession]:
    """Return a WorkSession ONLY if it belongs to the specified user."""
    return (
        db.session.query(WorkSession)
        .filter(WorkSession.id == session_id, WorkSession.user_id == user_id)
        .first()
    )


def start_focus_session(
    user_id: int,
    task_id: int,
    now: Optional[datetime] = None,
) -> tuple[Optional[WorkSession], Optional[str]]:
    """Start a new focus session for a task owned by user_id."""
    active = get_active_session_for_user(user_id)
    if active is not None:
        return (
            None,
            f"You already have an active focus session on '{active.task.title}'. "
            "Pause, complete, or cancel it before starting another.",
        )

    task = get_user_task(user_id, task_id)
    if task is None:
        return None, "Task not found or you do not have access to it."

    if task.status == "Completed":
        return None, "Cannot start a focus session on a completed task."

    current_time = now or utc_now_naive()
    work_session = WorkSession(
        user_id=user_id,
        task_id=task.id,
        started_at=current_time,
        resumed_at=current_time,
        paused_at=None,
        completed_at=None,
        accumulated_seconds=0,
        status="Running",
        created_at=current_time,
    )
    db.session.add(work_session)
    db.session.commit()
    return work_session, None


def pause_focus_session(
    work_session: WorkSession, now: Optional[datetime] = None
) -> tuple[bool, Optional[str]]:
    """Pause a Running focus session and lock in the elapsed work time."""
    if work_session.status != "Running":
        return False, "Only a running focus session can be paused."

    current_time = now or utc_now_naive()
    work_session.accumulated_seconds = compute_elapsed_seconds(work_session, now=current_time)
    work_session.paused_at = current_time
    work_session.resumed_at = None
    work_session.status = "Paused"
    db.session.commit()
    return True, None


def resume_focus_session(
    work_session: WorkSession, now: Optional[datetime] = None
) -> tuple[bool, Optional[str]]:
    """Resume a Paused focus session from its saved accumulated duration."""
    if work_session.status != "Paused":
        return False, "Only a paused focus session can be resumed."

    current_time = now or utc_now_naive()
    work_session.resumed_at = current_time
    work_session.paused_at = None
    work_session.status = "Running"
    db.session.commit()
    return True, None


def complete_focus_session(
    work_session: WorkSession, now: Optional[datetime] = None
) -> tuple[bool, Optional[str]]:
    """Complete an active focus session and persist actual work duration.

    Note: Intentionally does NOT mark the parent Task as Completed.
    """
    if work_session.status not in ACTIVE_SESSION_STATUSES:
        return False, "This focus session is already finished."

    current_time = now or utc_now_naive()
    work_session.accumulated_seconds = compute_elapsed_seconds(work_session, now=current_time)
    work_session.completed_at = current_time
    work_session.paused_at = None
    work_session.resumed_at = None
    work_session.status = "Completed"
    db.session.commit()
    return True, None


def cancel_focus_session(
    work_session: WorkSession, now: Optional[datetime] = None
) -> tuple[bool, Optional[str]]:
    """Cancel an active focus session safely without counting it toward completed focus time."""
    if work_session.status not in ACTIVE_SESSION_STATUSES:
        return False, "This focus session is already finished."

    current_time = now or utc_now_naive()
    work_session.accumulated_seconds = compute_elapsed_seconds(work_session, now=current_time)
    work_session.completed_at = current_time
    work_session.paused_at = None
    work_session.resumed_at = None
    work_session.status = "Cancelled"
    db.session.commit()
    return True, None


def get_session_history(user_id: int, limit: int = 20) -> list[WorkSession]:
    """Return the user's finished focus sessions (Completed & Cancelled), newest first."""
    return (
        db.session.query(WorkSession)
        .filter(
            WorkSession.user_id == user_id,
            WorkSession.status.in_(("Completed", "Cancelled")),
        )
        .order_by(WorkSession.completed_at.desc(), WorkSession.id.desc())
        .limit(limit)
        .all()
    )


def get_task_focus_seconds_map(user_id: int) -> dict[int, int]:
    """Return {task_id: total_completed_seconds} for all tasks belonging to user_id."""
    rows = (
        db.session.query(
            WorkSession.task_id,
            func.coalesce(func.sum(WorkSession.accumulated_seconds), 0),
        )
        .filter(
            WorkSession.user_id == user_id,
            WorkSession.status == "Completed",
        )
        .group_by(WorkSession.task_id)
        .all()
    )
    return {task_id: int(total) for task_id, total in rows}


def get_total_completed_focus_seconds(user_id: int) -> int:
    """Return total completed focus seconds recorded by user_id."""
    total = (
        db.session.query(func.coalesce(func.sum(WorkSession.accumulated_seconds), 0))
        .filter(
            WorkSession.user_id == user_id,
            WorkSession.status == "Completed",
        )
        .scalar()
    )
    return int(total or 0)


def get_focusable_tasks(user_id: int) -> list[Task]:
    """Return non-completed tasks owned by user_id sorted by effective priority."""
    from app.services.priority_service import priority_sort_key
    from app.services.task_service import sync_priorities_for_tasks

    tasks = (
        db.session.query(Task)
        .filter(Task.user_id == user_id, Task.status != "Completed")
        .all()
    )
    sync_priorities_for_tasks(tasks)
    tasks.sort(key=priority_sort_key)
    return tasks
