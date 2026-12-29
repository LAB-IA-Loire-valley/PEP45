"""Queue format conversions without exposing adaptation profiles or review routes."""

from time import time
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from src.adapters.exports.powerpoint import PPTX_MEDIA_TYPE
from src.adapters.word.formatter import DOCX_MEDIA_TYPE
from src.api.adaptations import upload_format
from src.api.jobs import ProgressView
from src.domain.jobs import JobStatus, SourceFormat, TargetFormat, document_name

router = APIRouter(prefix="/conversions", tags=["conversions"])
MEDIA = {
    "docx": DOCX_MEDIA_TYPE,
    "pdf": "application/pdf",
    "pptx": PPTX_MEDIA_TYPE,
    "xml": "application/xml",
    "zip": "application/zip",
}


class ConversionView(BaseModel):
    id: UUID
    target: TargetFormat
    status: JobStatus
    document_name: str
    source_format: SourceFormat
    result_name: str | None = None
    duration_seconds: int | None = None
    result_url: str | None = None
    error: str | None = None
    progress: ProgressView | None = None
    alerts: tuple[str, ...] = ()


def _require_conversion(request, job_id):
    job = request.app.state.jobs.get(job_id)
    if job is None or job.target is None:
        raise HTTPException(404, "Conversion introuvable.")
    return job


@router.post("", status_code=202)
def create_conversion(
    request: Request,
    response: Response,
    target: Annotated[TargetFormat, Form()],
    document: UploadFile,
) -> ConversionView:
    source_format = upload_format(document)
    job_id = uuid4()
    name = document_name(document.filename)
    request.app.state.job_files.write_source(job_id, document.file, source_format)
    request.app.state.jobs.enqueue(
        job_id,
        None,
        now=time(),
        source_format=source_format,
        target=target,
        document_name=name,
    )
    response.headers["Location"] = str(
        request.url_for("get_conversion", job_id=job_id).path
    )
    return ConversionView(
        id=job_id,
        target=target,
        status=JobStatus.QUEUED,
        document_name=name,
        source_format=source_format,
    )


def _result_path(files, job):
    path = files.result_path(job.id, job.claim_id).with_suffix("." + job.target)
    if job.target is TargetFormat.XML and not path.is_file():
        return path.with_suffix(".zip")
    return path


@router.get("/{job_id}")
def get_conversion(request: Request, job_id: UUID) -> ConversionView:
    job = _require_conversion(request, job_id)
    files = request.app.state.job_files
    view = ConversionView(
        id=job.id,
        target=job.target,
        status=job.status,
        error=job.error,
        document_name=job.document_name or "Document",
        source_format=job.source_format,
        progress=files.read_progress(job.id, job.claim_id)
        if job.status is JobStatus.RUNNING
        else None,
    )
    if job.status in (JobStatus.SUCCEEDED, JobStatus.FAILED):
        view.duration_seconds = files.duration_seconds(job.id, job.claim_id)
    if job.status is JobStatus.SUCCEEDED:
        path = _result_path(files, job)
        view.result_name = job.download_name(path.suffix[1:])
        view.result_url = str(
            request.url_for("download_conversion", job_id=job_id).path
        )
        view.alerts = files.read_review_alerts(job.id, job.claim_id)
    return view


@router.get("/{job_id}/result")
def download_conversion(request: Request, job_id: UUID) -> FileResponse:
    job = _require_conversion(request, job_id)
    if job.status is not JobStatus.SUCCEEDED or job.claim_id is None:
        raise HTTPException(409, "La conversion n’est pas encore disponible.")
    path = _result_path(request.app.state.job_files, job)
    if not path.is_file():
        raise HTTPException(404, "Fichier converti indisponible.")
    return FileResponse(
        path,
        filename=job.download_name(path.suffix[1:]),
        media_type=MEDIA[path.suffix[1:]],
        headers={"Cache-Control": "no-store"},
    )
