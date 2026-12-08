from pathlib import PurePath
from time import time
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from src.adapters.jobs import JobQueue
from src.adapters.word import DOCX_MEDIA_TYPE
from src.api.adaptations import read_upload
from src.api.profiles import Repository, require_profile
from src.domain.jobs import Job, JobStatus, SourceFormat

router = APIRouter(prefix="/adaptations/jobs", tags=["adaptations"])


class JobView(BaseModel):
    id: UUID
    status: JobStatus
    source_format: SourceFormat
    attempts: int
    error: str | None = None
    result_url: str | None = None


def _require_job(queue: JobQueue, job_id: UUID) -> Job:
    job = queue.get(job_id)
    if job is None:
        raise HTTPException(404, "Adaptation introuvable.")
    return job


@router.post("", status_code=202)
def create_adaptation_job(
    request: Request,
    response: Response,
    profile_id: Annotated[UUID, Form()],
    document: UploadFile,
    repository: Repository,
) -> JobView:
    profile = require_profile(repository, profile_id)
    try:
        source_format = SourceFormat(
            PurePath(document.filename or "").suffix.lower()[1:]
        )
    except ValueError as error:
        raise HTTPException(
            415, "Seuls les fichiers DOCX et PDF sont pris en charge."
        ) from error
    source = read_upload(document)
    job_id = uuid4()
    request.app.state.job_files.write_source(job_id, source, source_format)
    request.app.state.jobs.enqueue(
        job_id, profile, now=time(), source_format=source_format
    )
    response.headers["Location"] = str(
        request.url_for("get_adaptation_job", job_id=job_id).path
    )
    return JobView(
        id=job_id, status=JobStatus.QUEUED, attempts=0, source_format=source_format
    )


@router.get("/{job_id}")
def get_adaptation_job(job_id: UUID, request: Request) -> JobView:
    job = _require_job(request.app.state.jobs, job_id)
    result_url = None
    if job.status is JobStatus.SUCCEEDED:
        result_url = str(
            request.url_for("download_adaptation_result", job_id=job.id).path
        )
    return JobView(
        id=job.id,
        status=job.status,
        source_format=job.source_format,
        attempts=job.attempts,
        error=job.error,
        result_url=result_url,
    )


@router.get(
    "/{job_id}/result",
    response_class=FileResponse,
    responses={
        200: {
            "content": {
                DOCX_MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}}
            }
        }
    },
)
def download_adaptation_result(job_id: UUID, request: Request) -> FileResponse:
    job = _require_job(request.app.state.jobs, job_id)
    if job.status is not JobStatus.SUCCEEDED or job.claim_id is None:
        raise HTTPException(409, "Le résultat n’est pas disponible.")
    path = request.app.state.job_files.result_path(job.id, job.claim_id)
    if not path.is_file():
        raise HTTPException(503, "Le fichier résultat est indisponible.")
    return FileResponse(path, filename="adaptation.docx", media_type=DOCX_MEDIA_TYPE)
