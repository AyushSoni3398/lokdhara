from dataclasses import asdict
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from app.db import DbSession
from app.errors import ApiError
from app.modules.identity.deps import AdminUser, Context
from app.modules.ops import archive, status
from app.modules.ops.schemas import ArchiveSummaryOut, StatusOut
from app.modules.ops.scope import DateRange, Scope
from app.modules.processing.queue import utcnow
from app.modules.speakers.router import Cipher
from app.object_store import ObjectStore, get_object_store
from app.object_store.base import attachment_header

Store = Annotated[ObjectStore, Depends(get_object_store)]
Reason = Annotated[str, Query(min_length=archive.MIN_REASON_LENGTH, max_length=500)]
FromDay = Annotated[date | None, Query(alias="from")]
ToDay = Annotated[date | None, Query(alias="to")]

router = APIRouter(tags=["ops"])


@router.get("/admin/status")
def get_status(_admin: AdminUser, db: DbSession) -> StatusOut:
    """Whether backups, jobs and the disk are healthy, and what is waiting for an admin."""
    current = status.collect(db, utcnow(), status.disk_used_share())
    return StatusOut.model_validate(
        asdict(current) | {"backups": [asdict(b) for b in current.backups.values()]}
    )


def archive_scope(first_day: date | None, last_day: date | None) -> Scope:
    """Everything, or the submissions sent from `first_day` to `last_day` (ADR-037)."""
    if first_day is None and last_day is None:
        return Scope()
    if first_day is None or last_day is None:
        raise ApiError(422, "date_range_incomplete", "Give both the first and the last day.")
    if last_day < first_day:
        raise ApiError(422, "date_range_backwards", "The last day is before the first day.")
    return Scope(DateRange(first_day, last_day))


@router.get("/admin/archive/summary")
def archive_summary(
    _admin: AdminUser, db: DbSession, first_day: FromDay = None, last_day: ToDay = None
) -> ArchiveSummaryOut:
    """How many recordings, and how many bytes, a download of this range would hold."""
    found = archive.summary(db, archive_scope(first_day, last_day))
    return ArchiveSummaryOut.model_validate(asdict(found))


@router.get("/admin/archive.zip")
def download_archive(
    admin: AdminUser,
    reason: Reason,
    db: DbSession,
    cipher: Cipher,
    store: Store,
    context: Context,
    first_day: FromDay = None,
    last_day: ToDay = None,
) -> StreamingResponse:
    """Everything the app holds, unfiltered, as one zip (ADR-027), or only what was sent
    between two days (`from`, `to`; ADR-037). Plain GET, so an ordinary link starts the
    download; the reason is recorded in the audit log first. The zip is written while it is
    sent, so its size does not depend on the server's memory or disk."""
    scope = archive_scope(first_day, last_day)
    made_at = utcnow()
    contents = archive.collect(
        db, cipher, admin=admin, reason=reason, made_at=made_at, context=context, scope=scope
    )
    if scope.days is None:
        name = f"lokdhara-archive-{made_at:%Y-%m-%dT%H%M%SZ}.zip"
    else:
        name = f"lokdhara-archive-{scope.days.first_day}-to-{scope.days.last_day}.zip"
    return StreamingResponse(
        archive.zip_chunks(store, contents),
        media_type="application/zip",
        headers={"Content-Disposition": attachment_header(name), "Cache-Control": "no-store"},
    )
