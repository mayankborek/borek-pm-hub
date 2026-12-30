import uuid
from datetime import date

from pydantic import BaseModel


class WeeklyActivity(BaseModel):
    id: uuid.UUID
    kind: str
    title: str
    project_id: uuid.UUID
    project_name: str
    assignee_id: uuid.UUID | None
    assignee_name: str | None
    status: str | None
    status_category: str | None
    start_date: date | None
    due_date: date | None
    milestone_id: uuid.UUID | None = None
    milestone_name: str | None = None
    phase_name: str | None = None
    blocked: bool = False
    overdue: bool = False


class WeeklySummary(BaseModel):
    activities: int
    tasks: int
    milestones: int
    completed: int
    in_progress: int
    blocked: int


class WeeklyViewOut(BaseModel):
    start: date
    end: date
    activities: list[WeeklyActivity]
    summary: WeeklySummary
    members: list[tuple[uuid.UUID, str]] = []
