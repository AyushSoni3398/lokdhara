"""Which rows an admin archive holds: everything, or one date range (ADR-037).

A date range picks the submissions sent on those days (a draft counts from when it was
started) and, with them, everything that belongs to them: their recordings and files, texts,
reviews and reports, and their speakers' profiles, names and consents. The rows are picked by
sub-queries, so a range of a hundred thousand recordings never becomes a list in Python.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone

from sqlalchemy import ColumnElement, CompoundSelect, Select, false, func, or_, select, true

from app.modules.consents.models import ConsentRecord, WithdrawalRequest
from app.modules.identity.models import User
from app.modules.reports.models import Report
from app.modules.review.models import ReviewEvent
from app.modules.speakers.models import Speaker, SpeakerIdentity
from app.modules.submissions.models import (
    Recording,
    RelatedItem,
    Rendition,
    Submission,
    TextLayer,
    TextRevision,
)

# Days are counted in India time: everyone using Lokdhara is there, and India has no
# daylight saving, so a fixed offset needs no time-zone database on the server.
INDIA = timezone(timedelta(hours=5, minutes=30), "IST")

# Tables about the whole service rather than about recordings; only the full archive has them.
WHOLE_SERVICE_ONLY = frozenset(
    {"user_roles", "dataset_releases", "dataset_release_items", "export_requests", "audit_events"}
)


@dataclass(frozen=True)
class DateRange:
    """From the start of `first_day` to the end of `last_day`, India time."""

    first_day: date
    last_day: date

    @property
    def start(self) -> datetime:
        return datetime.combine(self.first_day, time(), INDIA).astimezone(UTC)

    @property
    def end(self) -> datetime:
        """The first moment after the range."""
        return datetime.combine(self.last_day + timedelta(days=1), time(), INDIA).astimezone(UTC)


def sent_at() -> ColumnElement[datetime]:
    """When a submission was sent, or started for a draft that never was."""
    return func.coalesce(Submission.submitted_at, Submission.created_at)


@dataclass(frozen=True)
class Scope:
    """The rows one archive holds. `days` None means all of them."""

    days: DateRange | None = None

    @property
    def is_everything(self) -> bool:
        return self.days is None

    def has_table(self, name: str) -> bool:
        return self.is_everything or name not in WHOLE_SERVICE_ONLY

    def submission_ids(self) -> Select[uuid.UUID]:
        query = select(Submission.id)
        if self.days is not None:
            query = query.where(sent_at() >= self.days.start, sent_at() < self.days.end)
        return query

    def speaker_ids(self) -> Select[uuid.UUID]:
        return select(Submission.speaker_id).where(Submission.id.in_(self.submission_ids()))

    def recording_ids(self) -> Select[uuid.UUID]:
        return select(Recording.id).where(Recording.submission_id.in_(self.submission_ids()))

    def user_ids(self) -> CompoundSelect[uuid.UUID]:
        """Who sent the submissions, and the speakers' own accounts."""
        sent_by = select(Submission.submitted_by).where(Submission.id.in_(self.submission_ids()))
        own = select(Speaker.linked_user_id).where(
            Speaker.id.in_(self.speaker_ids()), Speaker.linked_user_id.is_not(None)
        )
        return sent_by.union(own)

    def rows(self, name: str) -> ColumnElement[bool]:
        """The condition that picks this table's rows (TABLES names in archive.py)."""
        if self.is_everything:
            return true()
        if name in WHOLE_SERVICE_ONLY:
            return false()
        submissions = self.submission_ids()
        speakers = self.speaker_ids()
        match name:
            case "users":
                return User.id.in_(self.user_ids())
            case "speakers":
                return Speaker.id.in_(speakers)
            case "speaker_identities":
                return SpeakerIdentity.speaker_id.in_(speakers)
            case "consent_records":
                return ConsentRecord.speaker_id.in_(speakers)
            case "withdrawal_requests":
                return or_(
                    WithdrawalRequest.speaker_id.in_(speakers),
                    WithdrawalRequest.submission_id.in_(submissions),
                )
            case "submissions":
                return Submission.id.in_(submissions)
            case "related_items":
                return or_(
                    RelatedItem.submission_a.in_(submissions),
                    RelatedItem.submission_b.in_(submissions),
                )
            case "recordings":
                return Recording.submission_id.in_(submissions)
            case "renditions":
                return Rendition.recording_id.in_(self.recording_ids())
            case "text_layers":
                return TextLayer.submission_id.in_(submissions)
            case "text_revisions":
                layers = select(TextLayer.id).where(TextLayer.submission_id.in_(submissions))
                return TextRevision.layer_id.in_(layers)
            case "review_events":
                return ReviewEvent.submission_id.in_(submissions)
            case "reports":
                return Report.submission_id.in_(submissions)
            case _:
                # Small lists every item may point to: consent forms, prompts, topics.
                return true()
