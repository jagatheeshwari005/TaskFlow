"""Business logic for Task CRUD operations, validation, filtering, and priority sync."""

from datetime import datetime
from typing import Any, Mapping, Optional

from app.extensions import db
from app.models.task import IMPORTANCE_LEVELS, TASK_STATUSES, Task
from app.services.priority_service import (
    PriorityResult,
    apply_priority_to_task,
    calculate_task_priority,
    get_effective_priority,
    normalize_priority_override,
    priority_sort_key,
)

VALID_FILTERS = ("all", "pending", "in_progress", "completed", "overdue")
MAX_TITLE_LENGTH = 120
MAX_DESCRIPTION_LENGTH = 2000
MAX_CATEGORY_LENGTH = 50
MAX_DURATION_MINUTES = 1440  # 24 hours


def parse_deadline(raw_value: str) -> tuple[Optional[datetime], Optional[str]]:
    """Parse an HTML datetime-local string into a naive datetime object."""
    cleaned = (raw_value or "").strip()
    if not cleaned:
        return None, None

    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(cleaned, fmt), None
        except ValueError:
            continue

    return None, "Please enter a valid deadline date and time."


def validate_task_data(
    form_data: Mapping[str, Any],
) -> tuple[dict[str, Any], list[str], dict[str, str]]:
    """Validate and clean incoming task form fields.

    Returns:
        cleaned_data: Typed values ready for the Task SQLAlchemy model.
        errors: List of user-facing validation error messages.
        form_values: Raw trimmed strings so forms can re-render user input on error.
    """
    errors: list[str] = []

    title = (form_data.get("title") or "").strip()
    description = (form_data.get("description") or "").strip()
    category = (form_data.get("category") or "").strip()
    deadline_raw = (form_data.get("deadline") or "").strip()
    importance = (form_data.get("importance") or "Medium").strip()
    duration_raw = (form_data.get("estimated_duration") or "").strip()
    status = (form_data.get("status") or "Pending").strip()
    override_raw = (form_data.get("manual_priority_override") or "").strip()

    form_values = {
        "title": title,
        "description": description,
        "category": category or "General",
        "deadline": deadline_raw,
        "importance": importance,
        "estimated_duration": duration_raw,
        "status": status,
        "manual_priority_override": override_raw,
    }

    if not title:
        errors.append("Task title is required.")
    elif len(title) > MAX_TITLE_LENGTH:
        errors.append(f"Task title must be {MAX_TITLE_LENGTH} characters or fewer.")

    if len(description) > MAX_DESCRIPTION_LENGTH:
        errors.append(
            f"Description must be {MAX_DESCRIPTION_LENGTH} characters or fewer."
        )

    if not category:
        category = "General"
    elif len(category) > MAX_CATEGORY_LENGTH:
        errors.append(f"Category must be {MAX_CATEGORY_LENGTH} characters or fewer.")

    deadline, deadline_error = parse_deadline(deadline_raw)
    if deadline_error:
        errors.append(deadline_error)

    if importance not in IMPORTANCE_LEVELS:
        errors.append("Importance must be High, Medium, or Low.")

    estimated_duration: Optional[int] = None
    if duration_raw:
        try:
            estimated_duration = int(duration_raw)
        except ValueError:
            errors.append("Estimated duration must be a whole number of minutes.")
        else:
            if estimated_duration < 1 or estimated_duration > MAX_DURATION_MINUTES:
                errors.append(
                    f"Estimated duration must be between 1 and {MAX_DURATION_MINUTES} minutes."
                )

    if status not in TASK_STATUSES:
        errors.append("Status must be Pending, In Progress, or Completed.")

    manual_override, override_error = normalize_priority_override(override_raw)
    if override_error:
        errors.append(override_error)

    cleaned_data = {
        "title": title,
        "description": description,
        "category": category,
        "deadline": deadline,
        "importance": importance,
        "estimated_duration": estimated_duration,
        "status": status,
        "manual_priority_override": manual_override,
    }
    return cleaned_data, errors, form_values


def normalize_filter(raw_filter: str) -> str:
    """Return a safe filter key; unknown values default to 'all'."""
    key = (raw_filter or "all").strip().lower()
    return key if key in VALID_FILTERS else "all"


def sync_priorities_for_tasks(
    tasks: list[Task], now: Optional[datetime] = None
) -> dict[int, PriorityResult]:
    """Recalculate priority for each task so time-based urgency stays fresh.

    Commits only if any stored suggested_priority or priority_score changed.
    Returns a mapping of task.id -> PriorityResult (including live explanation).
    """
    results: dict[int, PriorityResult] = {}
    changed = False

    for task in tasks:
        old_suggested = task.suggested_priority
        old_score = task.priority_score
        result = apply_priority_to_task(task, now=now)
        results[task.id] = result

        if task.suggested_priority != old_suggested or task.priority_score != old_score:
            changed = True

    if changed:
        db.session.commit()

    return results


def list_tasks_for_user(
    user_id: int, status_filter: str = "all"
) -> tuple[list[Task], str, dict[int, PriorityResult]]:
    """Fetch only the specified user's tasks, refresh priorities, and sort by priority."""
    active_filter = normalize_filter(status_filter)
    query = db.session.query(Task).filter(Task.user_id == user_id)

    if active_filter == "pending":
        query = query.filter(Task.status == "Pending")
    elif active_filter == "in_progress":
        query = query.filter(Task.status == "In Progress")
    elif active_filter == "completed":
        query = query.filter(Task.status == "Completed")
    elif active_filter == "overdue":
        now = datetime.now()
        query = query.filter(
            Task.deadline.is_not(None),
            Task.deadline < now,
            Task.status != "Completed",
        )

    tasks = query.all()
    priority_map = sync_priorities_for_tasks(tasks)
    tasks.sort(key=priority_sort_key)
    return tasks, active_filter, priority_map


def get_task_counts(user_id: int) -> dict[str, int]:
    """Return basic per-filter counts (plus active High priority) for the user."""
    now = datetime.now()
    user_tasks = db.session.query(Task).filter(Task.user_id == user_id).all()
    sync_priorities_for_tasks(user_tasks, now=now)

    return {
        "all": len(user_tasks),
        "pending": sum(1 for t in user_tasks if t.status == "Pending"),
        "in_progress": sum(1 for t in user_tasks if t.status == "In Progress"),
        "completed": sum(1 for t in user_tasks if t.status == "Completed"),
        "overdue": sum(
            1
            for t in user_tasks
            if t.deadline is not None and t.deadline < now and t.status != "Completed"
        ),
        "high_priority": sum(
            1
            for t in user_tasks
            if t.status != "Completed" and get_effective_priority(t) == "High"
        ),
    }


def get_user_task(user_id: int, task_id: int) -> Optional[Task]:
    """Return a task ONLY if it belongs to the specified user."""
    return (
        db.session.query(Task)
        .filter(Task.id == task_id, Task.user_id == user_id)
        .first()
    )


def create_task(
    user_id: int, form_data: Mapping[str, Any]
) -> tuple[Optional[Task], list[str], dict[str, str]]:
    """Validate input, calculate suggested priority, and save a new task."""
    cleaned, errors, form_values = validate_task_data(form_data)
    if errors:
        return None, errors, form_values

    task = Task(user_id=user_id, **cleaned)
    apply_priority_to_task(task)
    db.session.add(task)
    db.session.commit()
    return task, [], form_values


def update_task(
    task: Task, form_data: Mapping[str, Any]
) -> tuple[Optional[Task], list[str], dict[str, str]]:
    """Validate input, update fields, and recalculate suggested priority."""
    cleaned, errors, form_values = validate_task_data(form_data)
    if errors:
        return None, errors, form_values

    for field, value in cleaned.items():
        setattr(task, field, value)

    # Always recalculate suggestion from the updated task details.
    apply_priority_to_task(task)
    db.session.commit()
    return task, [], form_values


def set_task_priority_override(
    task: Task, raw_override: Optional[str]
) -> tuple[bool, Optional[str]]:
    """Set a manual priority override or reset to automatic (None).

    Never overwrites suggested_priority or priority_score.
    """
    cleaned_override, error = normalize_priority_override(raw_override)
    if error:
        return False, error

    task.manual_priority_override = cleaned_override
    apply_priority_to_task(task)
    db.session.commit()
    return True, None


def get_task_priority_details(task: Task, now: Optional[datetime] = None) -> PriorityResult:
    """Return fresh priority calculation details for a single Task."""
    return calculate_task_priority(task, now=now)


def delete_task(task: Task) -> None:
    """Remove a task record from the database."""
    db.session.delete(task)
    db.session.commit()


def task_to_form_values(task: Task) -> dict[str, str]:
    """Convert an existing Task into string values for pre-filling the edit form."""
    return {
        "title": task.title,
        "description": task.description or "",
        "category": task.category or "General",
        "deadline": task.deadline_for_input,
        "importance": task.importance,
        "estimated_duration": (
            str(task.estimated_duration) if task.estimated_duration is not None else ""
        ),
        "status": task.status,
        "manual_priority_override": task.manual_priority_override or "",
    }


def default_form_values() -> dict[str, str]:
    """Return sensible defaults for a blank Add Task form."""
    return {
        "title": "",
        "description": "",
        "category": "General",
        "deadline": "",
        "importance": "Medium",
        "estimated_duration": "",
        "status": "Pending",
        "manual_priority_override": "",
    }
