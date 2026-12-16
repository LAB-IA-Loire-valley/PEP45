from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from src.domain.profiles import Profile


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class SourceFormat(StrEnum):
    DOCX = "docx"
    PDF = "pdf"
    XML = "xml"


@dataclass(frozen=True)
class Job:
    id: UUID
    profile: Profile
    source_format: SourceFormat
    selected_pages: tuple[int, ...] | None
    isbn_ean: str | None
    status: JobStatus
    attempts: int
    claim_id: UUID | None
    error: str | None
    review_pages: tuple[int, ...] = ()


@dataclass(frozen=True)
class Claim:
    id: UUID
    profile: Profile
    claim_id: UUID
    source_format: SourceFormat
    selected_pages: tuple[int, ...] | None
