"""Transparent rule-based available-time task recommendation engine (Module 4).

This module contains NO fake AI or machine learning. Every score and explanation
is derived strictly from the logged-in user's task attributes:
- Effective priority (including manual override): High (+50), Medium (+30), Low (+10)
- Deadline urgency: Overdue (+40), <=24h (+30), <=3 days (+20), <=7 days (+10), >7 days / none (0)
- Exact or close time fit within available time: +10
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from app.extensions import db
from app.models.task import Task
from app.services.priority_service import get_effective_priority
from app.services.task_service import sync_priorities_for_tasks

QUICK_TIME_PRESETS = (15, 30, 45, 60, 120)
MAX_AVAILABLE_MINUTES = 1440  # 24 hours

# Effective priority points
EFFECTIVE_PRIORITY_POINTS = {
    "High": 50,
    "Medium": 30,
    "Low": 10,
}

# Deadline urgency points
POINTS_OVERDUE = 40
POINTS_DUE_24_HOURS = 30
POINTS_DUE_3_DAYS = 20
POINTS_DUE_7_DAYS = 10

# Time-fit bonus
POINTS_CLOSE_FIT = 10
CLOSE_FIT_SPARE_MINUTES = 10
CLOSE_FIT_RATIO = 0.75


@dataclass(frozen=True)
class RankedRecommendation:
    """A single fitting task enriched with its recommendation score and explanation."""

    task: Task
    score: int
    effective_priority: str
    is_overdue: bool
    remaining_minutes: Optional[int]
    explanation: str


@dataclass(frozen=True)
class RecommendationOutcome:
    """Full result returned to the dashboard route for a recommendation request."""

    available_minutes: int
    status: str  # "recommended" | "none_fit" | "no_pending_tasks"
    recommendation: Optional[RankedRecommendation]
    total_fitting: int
    shown_position: int
    shown_task_ids: list[int]
    longer_tasks: list[Task]
    notice: Optional[str] = None


def parse_available_minutes(raw_value: Optional[str]) -> tuple[Optional[int], Optional[str]]:
    """Validate available time input as a positive whole number of minutes (1-1440)."""
    cleaned = (raw_value or "").strip()
    if not cleaned:
        return None, "Please enter how many minutes you have available."

    try:
        minutes = int(cleaned)
    except ValueError:
        return None, "Available time must be a whole number of minutes (for example, 30)."

    if minutes < 1:
        return None, "Available time must be at least 1 minute."
    if minutes > MAX_AVAILABLE_MINUTES:
        return None, f"Available time must be {MAX_AVAILABLE_MINUTES} minutes (24 hours) or fewer."

    return minutes, None


def _is_close_or_exact_fit(estimated_duration: Optional[int], available_minutes: int) -> bool:
    """Return True when a task uses all or most of the user's available time."""
    if estimated_duration is None or available_minutes <= 0:
        return False
    remaining = available_minutes - estimated_duration
    if remaining < 0:
        return False
    return (
        remaining <= CLOSE_FIT_SPARE_MINUTES
        or (estimated_duration / available_minutes) >= CLOSE_FIT_RATIO
    )


def score_task_for_time(
    task: Task,
    available_minutes: int,
    now: Optional[datetime] = None,
) -> RankedRecommendation:
    """Compute a transparent recommendation score and explanation for one fitting task."""
    current_time = now or datetime.now()
    score = 0
    reasons: list[str] = []

    # 1. Effective priority (respects manual overrides)
    effective_priority = get_effective_priority(task)
    priority_points = EFFECTIVE_PRIORITY_POINTS.get(effective_priority, 30)
    score += priority_points
    if task.manual_priority_override is not None:
        reasons.append(
            f"it has {effective_priority} effective priority (manual override, +{priority_points})"
        )
    else:
        reasons.append(f"it has {effective_priority} priority (+{priority_points})")

    # 2. Deadline urgency (no points if undated or > 7 days away)
    is_overdue = False
    if task.deadline is None:
        reasons.append("no deadline is set (+0)")
    elif task.deadline < current_time:
        is_overdue = True
        score += POINTS_OVERDUE
        reasons.append(f"its deadline is overdue (+{POINTS_OVERDUE})")
    else:
        time_left = task.deadline - current_time
        if time_left <= timedelta(hours=24):
            score += POINTS_DUE_24_HOURS
            reasons.append(f"its deadline is within 24 hours (+{POINTS_DUE_24_HOURS})")
        elif time_left <= timedelta(days=3):
            score += POINTS_DUE_3_DAYS
            reasons.append(f"its deadline is approaching within 3 days (+{POINTS_DUE_3_DAYS})")
        elif time_left <= timedelta(days=7):
            score += POINTS_DUE_7_DAYS
            reasons.append(f"its deadline is within 7 days (+{POINTS_DUE_7_DAYS})")
        else:
            reasons.append("its deadline is more than 7 days away (+0)")

    # 3. Duration fit vs available time
    remaining_minutes: Optional[int] = None
    if task.estimated_duration is None:
        reasons.append("no estimated duration is set yet (+0)")
    else:
        remaining_minutes = available_minutes - task.estimated_duration
        if _is_close_or_exact_fit(task.estimated_duration, available_minutes):
            score += POINTS_CLOSE_FIT
            if remaining_minutes == 0:
                reasons.append(
                    f"its {task.estimated_duration}-minute estimate matches your "
                    f"{available_minutes} minutes exactly (+{POINTS_CLOSE_FIT})"
                )
            else:
                reasons.append(
                    f"it takes {task.estimated_duration} min and closely fits your "
                    f"{available_minutes} minutes (+{POINTS_CLOSE_FIT})"
                )
        else:
            reasons.append(
                f"it takes {task.estimated_duration} min and fits inside your "
                f"{available_minutes} minutes with {remaining_minutes} min to spare"
            )

    if task.status == "In Progress":
        reasons.append("you have already started working on it")

    explanation = f"Recommended because {_join_reasons(reasons)}."

    return RankedRecommendation(
        task=task,
        score=score,
        effective_priority=effective_priority,
        is_overdue=is_overdue,
        remaining_minutes=remaining_minutes,
        explanation=explanation,
    )


def _join_reasons(reasons: list[str]) -> str:
    if not reasons:
        return "it fits your available time"
    if len(reasons) == 1:
        return reasons[0]
    if len(reasons) == 2:
        return f"{reasons[0]} and {reasons[1]}"
    return f"{', '.join(reasons[:-1])}, and {reasons[-1]}"


def _candidate_sort_key(rec: RankedRecommendation) -> tuple:
    """Highest score first, then earliest deadline, shortest duration, and task ID."""
    has_no_deadline = 1 if rec.task.deadline is None else 0
    deadline_val = rec.task.deadline or datetime.max
    has_no_duration = 1 if rec.task.estimated_duration is None else 0
    duration_val = rec.task.estimated_duration if rec.task.estimated_duration is not None else 999999
    return (-rec.score, has_no_deadline, deadline_val, has_no_duration, duration_val, rec.task.id)


def _longer_task_sort_key(task: Task) -> tuple:
    """Sort tasks that exceed available time by smallest duration first."""
    return (task.estimated_duration or 999999, task.id)


def get_ranked_candidates_for_user(
    user_id: int,
    available_minutes: int,
    now: Optional[datetime] = None,
) -> tuple[list[RankedRecommendation], list[Task], int]:
    """Return (fitting_ranked_recommendations, longer_tasks, total_active_tasks)."""
    current_time = now or datetime.now()

    active_tasks = (
        db.session.query(Task)
        .filter(Task.user_id == user_id, Task.status != "Completed")
        .all()
    )
    if not active_tasks:
        return [], [], 0

    # Ensure suggested_priority & priority_score reflect current time before ranking.
    sync_priorities_for_tasks(active_tasks, now=current_time)

    fitting: list[RankedRecommendation] = []
    longer: list[Task] = []

    for task in active_tasks:
        if task.estimated_duration is not None and task.estimated_duration > available_minutes:
            longer.append(task)
        else:
            fitting.append(score_task_for_time(task, available_minutes, now=current_time))

    fitting.sort(key=_candidate_sort_key)
    longer.sort(key=_longer_task_sort_key)
    return fitting, longer, len(active_tasks)


def recommend_next_task(
    user_id: int,
    available_minutes: int,
    shown_task_ids: Optional[list[int]] = None,
    now: Optional[datetime] = None,
) -> RecommendationOutcome:
    """Select the next suitable task without repeating already-shown ones prematurely.

    Security note: `shown_task_ids` is only used to skip IDs; candidate tasks are
    always queried fresh from the database filtered by `Task.user_id == user_id`.
    """
    fitting, longer, total_active = get_ranked_candidates_for_user(
        user_id, available_minutes, now=now
    )

    if total_active == 0:
        return RecommendationOutcome(
            available_minutes=available_minutes,
            status="no_pending_tasks",
            recommendation=None,
            total_fitting=0,
            shown_position=0,
            shown_task_ids=[],
            longer_tasks=[],
        )

    if not fitting:
        return RecommendationOutcome(
            available_minutes=available_minutes,
            status="none_fit",
            recommendation=None,
            total_fitting=0,
            shown_position=0,
            shown_task_ids=[],
            longer_tasks=longer,
        )

    fitting_ids = {rec.task.id for rec in fitting}
    # Keep only valid IDs that still belong to this user's fitting set.
    already_shown = [tid for tid in (shown_task_ids or []) if tid in fitting_ids]
    already_shown_set = set(already_shown)

    unseen = [rec for rec in fitting if rec.task.id not in already_shown_set]
    notice: Optional[str] = None

    if unseen:
        chosen = unseen[0]
        updated_shown = already_shown + [chosen.task.id]
        if len(fitting) == 1 and already_shown:
            notice = "This is the only suitable task that fits your available time."
    else:
        chosen = fitting[0]
        updated_shown = [chosen.task.id]
        if len(fitting) == 1:
            notice = "This is the only suitable task that fits your available time."
        else:
            notice = (
                f"You have viewed all {len(fitting)} suitable tasks — "
                "starting again from the top recommendation."
            )

    return RecommendationOutcome(
        available_minutes=available_minutes,
        status="recommended",
        recommendation=chosen,
        total_fitting=len(fitting),
        shown_position=len(updated_shown),
        shown_task_ids=updated_shown,
        longer_tasks=longer,
        notice=notice,
    )
