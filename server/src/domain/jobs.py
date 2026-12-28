import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePath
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


class TargetFormat(StrEnum):
    DOCX = "docx"
    PDF = "pdf"
    XML = "xml"
    PPTX = "pptx"


def document_name(filename: str | None) -> str:
    basename = (filename or "Document").replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(c for c in basename if c.isprintable())[:255]


@dataclass(frozen=True)
class Job:
    id: UUID
    profile: Profile | None
    source_format: SourceFormat
    selected_pages: tuple[int, ...] | None
    isbn_ean: str | None
    status: JobStatus
    attempts: int
    claim_id: UUID | None
    error: str | None
    review_pages: tuple[int, ...] = ()
    target: TargetFormat | None = None
    document_name: str | None = None

    def download_name(self, extension: str, *, final: bool = False) -> str:
        stem = (
            PurePath(document_name(self.document_name or "")).stem
            if self.document_name
            else ""
        )
        stem = re.sub(r'[<>:"/\\|?*]', "_", stem).strip(" .")
        if not stem:
            stem = "conversion" if self.target else "adaptation"
        suffix = "-final" if final else ""
        return stem[: 255 - len(suffix) - len(extension) - 1] + suffix + "." + extension


@dataclass(frozen=True)
class Claim:
    id: UUID
    profile: Profile | None
    claim_id: UUID
    source_format: SourceFormat
    selected_pages: tuple[int, ...] | None
    target: TargetFormat | None = None
