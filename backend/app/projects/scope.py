"""What a Project Offer and the locked dates mean for a project's roadmap. A module of its own,
because the milestones, the change requests and the projects all need it."""

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.preprojects.models import ProjectOffer
from app.projects.models import Project


async def made_from_offer(session: AsyncSession, project_id: uuid.UUID) -> bool:
    """Whether the project was created from the offer of a Pre-Project: its phases and milestones
    are the offer's, so they change only with an approved change request."""
    found = await session.scalar(
        select(ProjectOffer.id).where(
            ProjectOffer.project_id == project_id, ProjectOffer.pre_project_id.is_not(None)
        )
    )
    return found is not None


async def move_end(session: AsyncSession, project_id: uuid.UUID, due: date) -> dict[str, str]:
    """The project's dates are locked, so an approved change is what moves its end: later, when a
    milestone now ends after it. Never earlier, because other work may still need the time."""
    project = await session.get(Project, project_id)
    if project is None or project.target_end_date is None or due <= project.target_end_date:
        return {}
    before, project.target_end_date = project.target_end_date, due
    return {"project_end_from": before.isoformat(), "project_end_to": due.isoformat()}
