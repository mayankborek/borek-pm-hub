"""Reading an uploaded offer in the background (CR 1): `reading` becomes `draft` or `failed`.

It runs after the response of the upload was sent. The database is used before and after the
request to OpenAI, never during it: each step has a short transaction of its own.

A restart of the server can end a reading halfway. `fail_interrupted` therefore turns offers that
are read for too long into `failed`; it runs whenever Pre-Projects are listed, opened or uploaded.
Each attempt is known by the `version` the offer had when it started, so an attempt that was given
up can not overwrite anything later.
"""

import asyncio
import logging
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_audit
from app.core import storage
from app.core.database import get_sessionmaker
from app.preprojects import ai_extract
from app.preprojects.ai_extract import OfferReadError, OfferReadFailure, OfferReading
from app.preprojects.models import OfferStatus, PreProject, ProjectOffer, ProjectOfferVersion
from app.preprojects.schemas import OfferDraft
from app.users.models import User

logger = logging.getLogger("app.offers.reading")

# The whole attempt: the text of a very long PDF and the request (`ai_extract.TIMEOUT_SECONDS`).
READ_LIMIT_SECONDS = 180.0
# Longer than any attempt can take, so only readings that really ended are given up.
INTERRUPTED_AFTER = timedelta(minutes=5)

# The key in `extraction` for facts about the reading, next to the fields the AI found.
READING = "reading"
# Set there when the record was there before its offer. Its client then stays what it is: only a
# record made from the offer is named after it.
EXISTING_RECORD = "existing_record"


async def read_in_background(offer_id: uuid.UUID, attempt: int) -> None:
    """Never raises: whatever happens, the offer ends as `draft` or `failed`."""
    try:
        try:
            reading = await _read(offer_id, attempt)
            if reading is not None:
                await _finish(offer_id, attempt, reading)
        except OfferReadError as error:
            await _finish(offer_id, attempt, error.failure)
        except Exception as error:  # noqa: BLE001 - the offer must not stay in `reading`
            # Only the type: the message of a database error quotes the content.
            logger.error("Offer %s: reading failed with %s", offer_id, type(error).__name__)
            await _finish(offer_id, attempt, OfferReadFailure.INTERRUPTED)
    except Exception as error:  # noqa: BLE001 - e.g. no database: `fail_interrupted` ends it later
        logger.error("Offer %s: result not saved (%s)", offer_id, type(error).__name__)


async def _read(offer_id: uuid.UUID, attempt: int) -> OfferReading | None:
    async with get_sessionmaker()() as session:
        key = await session.scalar(
            select(ProjectOfferVersion.storage_key)
            .join(ProjectOffer, ProjectOffer.id == ProjectOfferVersion.offer_id)
            .where(
                ProjectOffer.id == offer_id,
                ProjectOffer.version == attempt,
                ProjectOffer.status == OfferStatus.READING.value,
                ProjectOfferVersion.number == ProjectOffer.current_version,
            )
        )
    if key is None:
        return None
    try:
        data = await asyncio.to_thread(storage.path_for(key).read_bytes)
    except OSError as error:
        raise OfferReadError(OfferReadFailure.FILE_MISSING, type(error).__name__) from None
    try:
        async with asyncio.timeout(READ_LIMIT_SECONDS):
            return await ai_extract.read_offer(data)
    except TimeoutError:
        raise OfferReadError(OfferReadFailure.TIMEOUT) from None


async def _finish(
    offer_id: uuid.UUID, attempt: int, result: OfferReading | OfferReadFailure
) -> None:
    async with get_sessionmaker()() as session:
        offer = await session.scalar(
            select(ProjectOffer).where(ProjectOffer.id == offer_id).with_for_update()
        )
        if (
            offer is None
            or offer.status != OfferStatus.READING.value
            or offer.version != attempt
            or offer.pre_project_id is None
        ):
            logger.warning("Offer %s: result of a reading that was given up is dropped", offer_id)
            return
        if isinstance(result, OfferReadFailure):
            await _fail(session, offer, result, actor=await _uploader(session, offer))
        else:
            await _save(session, offer, offer.pre_project_id, result)
        await session.commit()


async def _current(session: AsyncSession, offer: ProjectOffer) -> ProjectOfferVersion:
    return (
        await session.scalars(
            select(ProjectOfferVersion).where(
                ProjectOfferVersion.offer_id == offer.id,
                ProjectOfferVersion.number == offer.current_version,
            )
        )
    ).one()


async def _uploader(session: AsyncSession, offer: ProjectOffer) -> User | None:
    return await session.get(User, (await _current(session, offer)).created_by)


def facts(version: ProjectOfferVersion) -> dict[str, Any]:
    return dict((version.extraction or {}).get(READING) or {})


async def _save(
    session: AsyncSession, offer: ProjectOffer, record_id: uuid.UUID, result: OfferReading
) -> None:
    version = await _current(session, offer)
    about = {
        "page_count": result.page_count,
        "pages_without_text": result.pages_without_text,
        "model": result.model,
        "seconds": round(result.seconds, 1),
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
    }
    draft = OfferDraft.from_extraction(result.extraction)
    record = await session.scalar(
        select(PreProject).where(PreProject.id == record_id).with_for_update()
    )
    if record is not None:
        if facts(version).get(EXISTING_RECORD):
            draft.client = record.client_name
        elif draft.client:  # until now the name of the file
            record.client_name = draft.client
    version.form = draft.model_dump(mode="json")
    version.extraction = result.extraction.model_dump(mode="json") | {
        READING: facts(version) | about
    }
    offer.status = OfferStatus.DRAFT.value
    record_audit(
        session,
        await session.get(User, version.created_by),
        "offer.read",
        "offer",
        offer.id,
        after={"status": offer.status, "version": version.number} | about,
    )


async def _fail(
    session: AsyncSession, offer: ProjectOffer, failure: OfferReadFailure, *, actor: User | None
) -> None:
    """The record, the offer and its file stay."""
    version = await _current(session, offer)
    version.extraction = {READING: facts(version) | {"failure": failure.value}}
    offer.status = OfferStatus.FAILED.value
    record_audit(
        session,
        actor,
        "offer.read_failed",
        "offer",
        offer.id,
        after={"status": offer.status, "version": version.number, "failure": failure.value},
    )


async def fail_interrupted(session: AsyncSession) -> None:
    """End readings whose server is gone. The caller commits."""
    offers = await session.scalars(
        select(ProjectOffer)
        .where(
            ProjectOffer.status == OfferStatus.READING.value,
            ProjectOffer.updated_at < func.now() - INTERRUPTED_AFTER,
        )
        .with_for_update(skip_locked=True)
        .execution_options(populate_existing=True)
    )
    for offer in offers.all():
        await _fail(session, offer, OfferReadFailure.INTERRUPTED, actor=None)
    await session.flush()
