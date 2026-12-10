from pathlib import PurePath
from time import time
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ValidationError

from src.adapters.jobs import JobQueue
from src.adapters.pdf_text import preview_pdf_page
from src.adapters.word import DOCX_MEDIA_TYPE, DocumentTooLarge, InvalidDocument
from src.api.adaptations import validate_upload
from src.api.profiles import Repository, require_profile
from src.domain.book_reference import normalize_book_reference
from src.domain.jobs import Job, JobStatus, SourceFormat
from src.domain.pdf_pages import parse_page_selection
from src.domain.profiles import ProfileOverrides

router = APIRouter(prefix="/adaptations/jobs", tags=["adaptations"])


class JobView(BaseModel):
    id: UUID
    status: JobStatus
    source_format: SourceFormat
    selected_pages: tuple[int, ...] | None = None
    isbn_ean: str | None = None
    attempts: int
    error: str | None = None
    result_url: str | None = None


class PdfPreview(BaseModel):
    page_count: int
    page: int
    text: str | None
    limitation: str | None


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
    pages: Annotated[str | None, Form(max_length=200)] = None,
    isbn_ean: Annotated[str | None, Form(max_length=32)] = None,
    profile_overrides: Annotated[str | None, Form(max_length=512)] = None,
) -> JobView:
    profile = require_profile(repository, profile_id)
    if profile_overrides is not None:
        try:
            overrides = ProfileOverrides.model_validate_json(profile_overrides)
        except ValidationError as error:
            raise HTTPException(
                422, "Les réglages ponctuels du profil sont invalides."
            ) from error
        profile = profile.model_copy(update=overrides.model_dump(exclude_unset=True))
    try:
        source_format = SourceFormat(
            PurePath(document.filename or "").suffix.lower()[1:]
        )
    except ValueError as error:
        raise HTTPException(
            415, "Seuls les fichiers DOCX et PDF sont pris en charge."
        ) from error
    selected_pages = None
    if pages is not None:
        if source_format is not SourceFormat.PDF:
            raise HTTPException(422, "La sélection de pages est réservée au PDF.")
        try:
            selected_pages = parse_page_selection(pages)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
    book_reference = None
    if isbn_ean is not None:
        try:
            book_reference = normalize_book_reference(isbn_ean)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
    validate_upload(document, source_format)
    job_id = uuid4()
    request.app.state.job_files.write_source(job_id, document.file, source_format)
    request.app.state.jobs.enqueue(
        job_id,
        profile,
        now=time(),
        source_format=source_format,
        selected_pages=selected_pages,
        isbn_ean=book_reference,
    )
    response.headers["Location"] = str(
        request.url_for("get_adaptation_job", job_id=job_id).path
    )
    return JobView(
        id=job_id,
        status=JobStatus.QUEUED,
        attempts=0,
        source_format=source_format,
        selected_pages=selected_pages,
        isbn_ean=book_reference,
    )


@router.post("/pdf-preview")
def preview_pdf(
    document: UploadFile, page: Annotated[int, Form(ge=1)] = 1
) -> PdfPreview:
    if PurePath(document.filename or "").suffix.lower() != ".pdf":
        raise HTTPException(415, "L’aperçu textuel accepte uniquement les PDF.")
    validate_upload(document, SourceFormat.PDF)
    try:
        page_count, text, limitation = preview_pdf_page(document.file, page)
    except DocumentTooLarge as error:
        raise HTTPException(413, str(error)) from error
    except InvalidDocument as error:
        raise HTTPException(422, str(error)) from error
    return PdfPreview(
        page_count=page_count, page=page, text=text, limitation=limitation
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
        selected_pages=job.selected_pages,
        isbn_ean=job.isbn_ean,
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
