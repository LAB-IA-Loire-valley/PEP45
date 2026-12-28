from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Column,
    Float,
    Index,
    Integer,
    String,
    Table,
    Uuid,
    and_,
    insert,
    or_,
    select,
    update,
)
from sqlalchemy.engine import Engine, RowMapping

from src.adapters.storage.database import metadata
from src.adapters.storage.pagination import decode_cursor, encode_cursor, pattern
from src.domain.jobs import Claim, Job, JobStatus, SourceFormat, TargetFormat
from src.domain.profiles import Profile

jobs = Table(
    "adaptation_jobs",
    metadata,
    Column("id", Uuid(), primary_key=True),
    Column("profile_snapshot", JSON(none_as_null=True)),
    Column("target_format", String(4)),
    Column(
        "source_format", String(4), nullable=False, server_default=SourceFormat.DOCX
    ),
    Column("selected_pages", JSON(none_as_null=True)),
    Column("isbn_ean", String(13)),
    Column("document_name", String(255)),
    Column("status", String(16), nullable=False),
    Column("created_at", Float(), nullable=False),
    Column("attempts", Integer(), nullable=False),
    Column("claim_id", Uuid()),
    Column("lease_until", Float()),
    Column("error", String(240)),
    Column("review_pages", JSON(none_as_null=True)),
    Index("ix_adaptation_jobs_pending", "status", "created_at"),
)
MAX_ATTEMPTS = 3


def _job(row: RowMapping) -> Job:
    return Job(
        id=row.id,
        document_name=row.document_name,
        profile=Profile.model_validate(row.profile_snapshot)
        if row.profile_snapshot is not None
        else None,
        target=TargetFormat(row.target_format) if row.target_format else None,
        source_format=SourceFormat(row.source_format),
        selected_pages=tuple(row.selected_pages)
        if row.selected_pages is not None
        else None,
        isbn_ean=row.isbn_ean,
        status=JobStatus(row.status),
        attempts=row.attempts,
        claim_id=row.claim_id,
        error=row.error,
        review_pages=tuple(row.review_pages or ()),
    )


class JobQueue:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def enqueue(
        self,
        job_id: UUID,
        profile: Profile | None,
        *,
        now: float,
        source_format: SourceFormat = SourceFormat.DOCX,
        selected_pages: tuple[int, ...] | None = None,
        isbn_ean: str | None = None,
        document_name: str | None = None,
        target: TargetFormat | None = None,
    ) -> None:
        if (profile is None) == (target is None):
            raise ValueError("Une tâche requiert un profil ou un format de conversion.")
        with self.engine.begin() as connection:
            connection.execute(
                insert(jobs).values(
                    id=job_id,
                    profile_snapshot=profile.model_dump(mode="json")
                    if profile is not None
                    else None,
                    target_format=target,
                    source_format=source_format,
                    selected_pages=selected_pages,
                    isbn_ean=isbn_ean,
                    document_name=document_name,
                    status=JobStatus.QUEUED,
                    created_at=now,
                    attempts=0,
                )
            )

    def get(self, job_id: UUID) -> Job | None:
        statement = select(jobs).where(jobs.c.id == job_id)
        with self.engine.connect() as connection:
            row = connection.execute(statement).mappings().one_or_none()
        return _job(row) if row is not None else None

    def search(self, query, limit, cursor):
        table = jobs.c
        statement = select(jobs).where(table.target_format.is_(None))
        if query:
            statement = statement.where(
                or_(
                    table.document_name.ilike(pattern(query), escape="\\"),
                    table.profile_snapshot["name"]
                    .as_string()
                    .ilike(pattern(query), escape="\\"),
                    table.isbn_ean.ilike(pattern(query), escape="\\"),
                )
            )
        position = decode_cursor(cursor, query, numeric=True)
        if position:
            created, identifier = position
            statement = statement.where(
                or_(
                    table.created_at < created,
                    and_(table.created_at == created, table.id < identifier),
                )
            )
        with self.engine.connect() as conn:
            rows = (
                conn.execute(
                    statement.order_by(table.created_at.desc(), table.id.desc()).limit(
                        limit + 1
                    )
                )
                .mappings()
                .all()
            )
        selected = rows[:limit]
        return selected, encode_cursor(
            query, selected[-1].created_at, selected[-1].id
        ) if len(rows) > limit else None

    def claim(self, *, now: float, lease_seconds: float) -> Claim | None:
        expired = and_(jobs.c.status == JobStatus.RUNNING, jobs.c.lease_until <= now)
        available = or_(
            jobs.c.status == JobStatus.QUEUED,
            and_(expired, jobs.c.attempts < MAX_ATTEMPTS),
        )
        candidate = (
            select(jobs.c.id)
            .where(available)
            .order_by(jobs.c.created_at, jobs.c.id)
            .limit(1)
            .with_for_update(skip_locked=True)
            .scalar_subquery()
        )
        claim_id = uuid4()
        with self.engine.begin() as connection:
            connection.execute(
                update(jobs)
                .where(expired, jobs.c.attempts >= MAX_ATTEMPTS)
                .values(
                    status=JobStatus.FAILED,
                    lease_until=None,
                    claim_id=None,
                    error="Le traitement a été interrompu trop de fois.",
                )
            )
            row = (
                connection.execute(
                    update(jobs)
                    .where(jobs.c.id == candidate, available)
                    .values(
                        status=JobStatus.RUNNING,
                        claim_id=claim_id,
                        lease_until=now + lease_seconds,
                        attempts=jobs.c.attempts + 1,
                    )
                    .returning(
                        jobs.c.id,
                        jobs.c.profile_snapshot,
                        jobs.c.target_format,
                        jobs.c.source_format,
                        jobs.c.selected_pages,
                    )
                )
                .mappings()
                .one_or_none()
            )
        if row is None:
            return None
        return Claim(
            id=row.id,
            profile=Profile.model_validate(row.profile_snapshot)
            if row.profile_snapshot is not None
            else None,
            target=TargetFormat(row.target_format) if row.target_format else None,
            claim_id=claim_id,
            source_format=SourceFormat(row.source_format),
            selected_pages=tuple(row.selected_pages)
            if row.selected_pages is not None
            else None,
        )

    def renew(self, claim: Claim, *, now: float, lease_seconds: float) -> bool:
        with self.engine.begin() as connection:
            result = connection.execute(
                update(jobs)
                .where(
                    jobs.c.id == claim.id,
                    jobs.c.status == JobStatus.RUNNING,
                    jobs.c.claim_id == claim.claim_id,
                    jobs.c.lease_until > now,
                )
                .values(lease_until=now + lease_seconds)
            )
        return result.rowcount == 1

    def finish(
        self, claim: Claim, *, error: str | None, review_pages: tuple[int, ...] = ()
    ) -> bool:
        with self.engine.begin() as connection:
            result = connection.execute(
                update(jobs)
                .where(
                    jobs.c.id == claim.id,
                    jobs.c.status == JobStatus.RUNNING,
                    jobs.c.claim_id == claim.claim_id,
                )
                .values(
                    status=JobStatus.SUCCEEDED if error is None else JobStatus.FAILED,
                    error=error,
                    review_pages=review_pages or None,
                    lease_until=None,
                )
            )
        return result.rowcount == 1
