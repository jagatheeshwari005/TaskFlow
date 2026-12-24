"""Business logic for Task CRUD operations, validation, and filtering."""

from datetime import datetime
from typing import Any, Mapping, Optional

from app.extensions import db
from app.models.task import IMPORTANCE_LEVELS, TASK_STATUSES, Task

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


def validate_task_data(form_data: Mapping[str, Any]) -> tuple[dict[str, Any], list[str], dict[str, str]]:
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

    form_values = {
        "title": title,
        "description": description,
        "category": category or "General",
        "deadline": deadline_raw,
        "importance": importance,
        "estimated_duration": duration_raw,
        "status": status,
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

    cleaned_data = {
        "title": title,
        "description": description,
        "category": category,
        "deadline": deadline,
        "importance": importance,
        "estimated_duration": estimated_duration,
        "status": status,
    }
    return cleaned_data, errors, form_values


def normalize_filter(raw_filter: str) -> str:
    """Return a safe filter key; unknown values default to 'all'."""
    key = (raw_filter or "all").strip().lower()
    return key if key in VALID_FILTERS else "all"


def list_tasks_for_user(user_id: int, status_filter: str = "all") -> tuple[list[Task], str]:
    """Fetch only the specified user's tasks, filtered and sorted by deadline."""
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

    # Tasks with deadlines appear first (earliest deadline on top), then undated tasks.
    tasks = query.order_by(
        Task.deadline.is_(None),
        Task.deadline.asc(),
        Task.created_at.desc(),
    ).all()
    return tasks, active_filter


def get_task_counts(user_id: int) -> dict[str, int]:
    """Return basic per-filter counts for the logged-in user's task list."""
    now = datetime.now()
    base = db.session.query(Task).filter(Task.user_id == user_id)

    return {
        "all": base.count(),
        "pending": base.filter(Task.status == "Pending").count(),
        "in_progress": base.filter(Task.status == "In Progress").count(),
        "completed": base.filter(Task.status == "Completed").count(),
        "overdue": base.filter(
            Task.deadline.is_not(None),
            Task.deadline < now,
            Task.status != "Completed",
        ).count(),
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
    """Validate input and create a new task owned by user_id."""
    cleaned, errors, form_values = validate_task_data(form_data)
    if errors:
        return None, errors, form_values

    task = Task(user_id=user_id, **cleaned)
    db.session.add(task)
    db.session.commit()
    return task, [], form_values


def update_task(
    task: Task, form_data: Mapping[str, Any]
) -> tuple[Optional[Task], list[str], dict[str, str]]:
    """Validate input and update an existing Task object."""
    cleaned, errors, form_values = validate_task_data(form_data)
    if errors:
        return None, errors, form_values

    for field, value in cleaned.items():
        setattr(task, field, value)

    db.session.commit()
    return task, [], form_values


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
    }
