"""Rule-based automatic priority calculation engine for TaskFlow.

This module uses transparent, deterministic scoring rules (not AI/ML):
- Deadline urgency: Overdue (+50), <=24h (+40), <=3 days (+25), <=7 days (+10), >7 days / none (0)
- Importance: High (+30), Medium (+20), Low (+10)
- Estimated duration: <=30 min (+5), 31-60 min (+3), >60 min / unset (0)
- Completed status: Not treated as an active priority (score 0, suggested Low)
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

PRIORITY_LEVELS = ("High", "Medium", "Low")

# Score thresholds for suggested priority
HIGH_PRIORITY_THRESHOLD = 60
MEDIUM_PRIORITY_THRESHOLD = 30

# Deadline points
POINTS_OVERDUE = 50
POINTS_DUE_24_HOURS = 40
POINTS_DUE_3_DAYS = 25
POINTS_DUE_7_DAYS = 10
POINTS_DUE_LATER = 0

# Importance points
IMPORTANCE_POINTS = {
    "High": 30,
    "Medium": 20,
    "Low": 10,
}

# Duration quick-win points
POINTS_SHORT_TASK = 5   # <= 30 minutes
POINTS_MEDIUM_TASK = 3  # 31-60 minutes
POINTS_LONG_TASK = 0    # > 60 minutes or not specified

PRIORITY_RANK = {
    "High": 3,
    "Medium": 2,
    "Low": 1,
}


@dataclass(frozen=True)
class PriorityResult:
    """Output produced by the priority calculation engine."""

    score: int
    suggested_priority: str
    explanation: str
    is_active: bool
    reasons: tuple[str, ...]


def _join_reasons(reasons: list[str]) -> str:
    """Join reason phrases into natural English ('a', 'a and b', 'a, b, and c')."""
    if not reasons:
        return "no urgency factors apply"
    if len(reasons) == 1:
        return reasons[0]
    if len(reasons) == 2:
        return f"{reasons[0]} and {reasons[1]}"
    return f"{', '.join(reasons[:-1])}, and {reasons[-1]}"


def calculate_priority(
    *,
    deadline: Optional[datetime],
    importance: str,
    estimated_duration: Optional[int],
    status: str,
    now: Optional[datetime] = None,
) -> PriorityResult:
    """Calculate score, suggested priority, and explanation from task attributes.

    Pass `now` in automated tests to make deadline calculations deterministic.
    """
    if status == "Completed":
        return PriorityResult(
            score=0,
            suggested_priority="Low",
            explanation="Not actively prioritized because this task is already completed.",
            is_active=False,
            reasons=("task is completed (0)",),
        )

    current_time = now or datetime.now()
    score = 0
    reasons: list[str] = []

    # 1. Deadline urgency & overdue check
    if deadline is None:
        reasons.append("no deadline is set (+0)")
    elif deadline < current_time:
        score += POINTS_OVERDUE
        reasons.append(f"the deadline is overdue (+{POINTS_OVERDUE})")
    else:
        time_left = deadline - current_time
        if time_left <= timedelta(hours=24):
            score += POINTS_DUE_24_HOURS
            reasons.append(f"the deadline is within 24 hours (+{POINTS_DUE_24_HOURS})")
        elif time_left <= timedelta(days=3):
            score += POINTS_DUE_3_DAYS
            reasons.append(f"the deadline is approaching within 3 days (+{POINTS_DUE_3_DAYS})")
        elif time_left <= timedelta(days=7):
            score += POINTS_DUE_7_DAYS
            reasons.append(f"the deadline is within 7 days (+{POINTS_DUE_7_DAYS})")
        else:
            score += POINTS_DUE_LATER
            reasons.append("the deadline is more than 7 days away (+0)")

    # 2. User-defined importance
    normalized_importance = importance if importance in IMPORTANCE_POINTS else "Medium"
    imp_points = IMPORTANCE_POINTS[normalized_importance]
    score += imp_points
    reasons.append(f"importance is {normalized_importance} (+{imp_points})")

    # 3. Estimated duration (short tasks receive a small boost)
    if estimated_duration is not None:
        if estimated_duration <= 30:
            score += POINTS_SHORT_TASK
            reasons.append(f"it can be done in 30 min or less (+{POINTS_SHORT_TASK})")
        elif estimated_duration <= 60:
            score += POINTS_MEDIUM_TASK
            reasons.append(f"it takes 31–60 minutes (+{POINTS_MEDIUM_TASK})")

    # Note active status clearly without adding hidden points
    if status == "In Progress":
        reasons.append("work is already in progress")

    # 4. Map numeric score to priority label
    if score >= HIGH_PRIORITY_THRESHOLD:
        suggested = "High"
    elif score >= MEDIUM_PRIORITY_THRESHOLD:
        suggested = "Medium"
    else:
        suggested = "Low"

    explanation = f"{suggested} priority because {_join_reasons(reasons)}."

    return PriorityResult(
        score=score,
        suggested_priority=suggested,
        explanation=explanation,
        is_active=True,
        reasons=tuple(reasons),
    )


def calculate_task_priority(task, now: Optional[datetime] = None) -> PriorityResult:
    """Convenience wrapper to calculate priority directly from a Task model."""
    return calculate_priority(
        deadline=task.deadline,
        importance=task.importance,
        estimated_duration=task.estimated_duration,
        status=task.status,
        now=now,
    )


def apply_priority_to_task(task, now: Optional[datetime] = None) -> PriorityResult:
    """Update a Task's stored suggested_priority and priority_score in place.

    Never modifies manual_priority_override.
    """
    result = calculate_task_priority(task, now=now)
    task.suggested_priority = result.suggested_priority
    task.priority_score = result.score
    return result


def get_effective_priority(task) -> str:
    """Return manual override if set; otherwise return the suggested priority."""
    return task.manual_priority_override or task.suggested_priority


def normalize_priority_override(raw_value: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """Validate an optional manual priority override value.

    Empty string, None, or 'auto' means reset to automatic priority (stored as None).
    Returns (cleaned_value, error_message).
    """
    cleaned = (raw_value or "").strip()
    if not cleaned or cleaned.lower() == "auto":
        return None, None
    if cleaned in PRIORITY_LEVELS:
        return cleaned, None
    return None, "Priority override must be High, Medium, Low, or Automatic."


def priority_sort_key(task) -> tuple:
    """Sort key: active tasks first, then effective priority, score, and deadline."""
    is_completed = 1 if task.status == "Completed" else 0
    effective_rank = PRIORITY_RANK.get(get_effective_priority(task), 0)
    has_no_deadline = 1 if task.deadline is None else 0
    deadline_value = task.deadline or datetime.max
    return (is_completed, -effective_rank, -task.priority_score, has_no_deadline, deadline_value)
