from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from src.domain.profiles import Profile


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


@dataclass(frozen=True)
class Job:
    id: UUID
    profile: Profile
    status: JobStatus
    attempts: int
    claim_id: UUID | None
    error: str | None


@dataclass(frozen=True)
class Claim:
    id: UUID
    profile: Profile
    claim_id: UUID
