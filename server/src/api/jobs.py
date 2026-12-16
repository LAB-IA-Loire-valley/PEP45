from pathlib import PurePath
from time import time
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ValidationError

from src.adapters.jobs import JobQueue
from src.adapters.pdf_text import preview_pdf_page
from src.adapters.review import Review, image_of
from src.adapters.word import DOCX_MEDIA_TYPE, DocumentTooLarge, InvalidDocument
from src.api.adaptations import validate_upload
from src.api.profiles import Repository, require_profile
from src.domain.book_reference import normalize_book_reference
from src.domain.jobs import Job, JobStatus, SourceFormat
from src.domain.pdf_pages import parse_page_selection
from src.domain.profiles import ProfileOverrides

router = APIRouter(prefix="/adaptations/jobs", tags=["adaptations"])


class ProgressView(BaseModel):
    stage: str
    page: int | None = None


class JobView(BaseModel):
    id: UUID
    status: JobStatus
    source_format: SourceFormat
    selected_pages: tuple[int, ...] | None = None
    isbn_ean: str | None = None
    attempts: int
    error: str | None = None
    result_url: str | None = None
    pdf_available: bool = False
    review_pages: tuple[int, ...] = ()
    review_available: bool = False
    validated: bool = False
    progress: ProgressView | None = None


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
    profile_overrides: Annotated[str | None, Form(max_length=4096)] = None,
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
        document_name="".join(
            c
            for c in (document.filename or "Document")
            .replace("\\", "/")
            .rsplit("/", 1)[-1]
            if c.isprintable()
        )[:255],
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
    state = None
    pdf_available = False
    if job.status is JobStatus.SUCCEEDED and job.claim_id is not None:
        result_url = str(
            request.url_for("download_adaptation_result", job_id=job.id).path
        )
        review = Review(request.app.state.job_files.result_path(job.id, job.claim_id))
        state = review.state() if job.source_format is SourceFormat.PDF else None
        pdf_available = review.result(state).with_suffix(".pdf").is_file()
    return JobView(
        id=job.id,
        status=job.status,
        source_format=job.source_format,
        selected_pages=job.selected_pages,
        isbn_ean=job.isbn_ean,
        attempts=job.attempts,
        error=job.error,
        result_url=result_url,
        pdf_available=pdf_available,
        review_pages=tuple(
            int(n) for n in state["alerts"] if int(n) not in state["validated"]
        )
        if state
        else job.review_pages,
        review_available=bool(state),
        validated=bool(state and len(state["pages"]) == len(state["validated"])),
        progress=request.app.state.job_files.read_progress(job.id, job.claim_id)
        if job.status == JobStatus.RUNNING
        else None,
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
def download_adaptation_result(
    job_id: UUID, request: Request, format: Literal["docx", "pdf"] = "docx"
) -> FileResponse:
    job = _require_job(request.app.state.jobs, job_id)
    if job.status is not JobStatus.SUCCEEDED or job.claim_id is None:
        raise HTTPException(409, "Le résultat n’est pas disponible.")
    path = request.app.state.job_files.result_path(job.id, job.claim_id)
    review = Review(path)
    path = review.result(review.state())
    if format == "pdf":
        pdf = path.with_suffix(".pdf")
        if not pdf.is_file():
            raise HTTPException(404, "Le PDF de cette adaptation est indisponible.")
        return FileResponse(
            pdf, filename="adaptation.pdf", media_type="application/pdf"
        )
    if not path.is_file():
        raise HTTPException(503, "Le fichier résultat est indisponible.")
    return FileResponse(path, filename="adaptation.docx", media_type=DOCX_MEDIA_TYPE)


class ReviewChange(BaseModel):
    revision: str
    approved: bool = Field(alias="validate")
    edits: dict[int, Annotated[str, Field(min_length=1, max_length=16000)]]


def _review_context(request, job_id, number):
    job = _require_job(request.app.state.jobs, job_id)
    if job.status != JobStatus.SUCCEEDED or job.source_format != SourceFormat.PDF:
        raise HTTPException(
            409, "La relecture est disponible après le traitement du PDF."
        )
    files = request.app.state.job_files
    review = Review(files.result_path(job_id, job.claim_id))
    state = review.state()
    if not state or number not in state["pages"]:
        raise HTTPException(404, "Page indisponible pour cette adaptation.")
    return job, review, state


@router.get("/{job_id}/review/{number}")
def read_review(request: Request, job_id: UUID, number: int):
    _, review, state = _review_context(request, job_id, number)
    return review.view(state, number)


@router.get("/{job_id}/review/{number}/source")
def source_preview(request: Request, job_id: UUID, number: int):
    _review_context(request, job_id, number)
    path = request.app.state.job_files.source_path(job_id, SourceFormat.PDF)
    return Response(image_of(path, number), media_type="image/png")


@router.get("/{job_id}/review/{number}/preview/{output_page}")
def adapted_preview(request: Request, job_id: UUID, number: int, output_page: int):
    _, review, state = _review_context(request, job_id, number)
    if not 1 <= output_page <= state["preview"]:
        raise HTTPException(404, "Page indisponible.")
    return Response(
        image_of(review.result(state).with_suffix(".pdf"), output_page),
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


@router.put("/{job_id}/review/{number}")
def change_review(request: Request, job_id: UUID, number: int, change: ReviewChange):
    import fcntl

    job, review, _ = _review_context(request, job_id, number)
    with (review.root / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise HTTPException(
                409, "Enregistrement en cours. Rechargez la relecture."
            ) from exc
        state = review.state()
        if change.revision != state["revision"]:
            raise HTTPException(
                409,
                "Une autre version existe. Rechargez la relecture avant de corriger.",
            )
        editable = {
            block["index"]
            for block in review.view(state, number)["blocks"]
            if "text" in block
        }
        for index, text in change.edits.items():
            if (
                index not in editable
                or not text.strip()
                or any(ord(c) < 32 and c not in "\n\t" for c in text)
            ):
                raise HTTPException(422, "Correction de texte invalide.")
        review.update(state, number, change.edits, change.approved, job.profile)
        return review.view(state, number)


@router.get("/{job_id}/source-thumbnail")
def source_thumbnail(
    request: Request, job_id: UUID, page: Annotated[int, Query(ge=1)] = 1
):
    from pypdfium2 import PdfiumError

    job = _require_job(request.app.state.jobs, job_id)
    if job.source_format != SourceFormat.PDF:
        raise HTTPException(415, "L’aperçu est disponible pour les PDF.")
    source = request.app.state.job_files.source_path(job_id, SourceFormat.PDF)
    try:
        return Response(
            image_of(source, page),
            media_type="image/png",
            headers={"Cache-Control": "private, max-age=3600"},
        )
    except IndexError as exc:
        raise HTTPException(404, "Page indisponible.") from exc
    except (PdfiumError, OSError) as exc:
        raise HTTPException(503, "Aperçu indisponible.") from exc


@router.get("")
def search_jobs(
    request: Request,
    q: Annotated[str, Query(max_length=120)] = "",
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    cursor: Annotated[str | None, Query(max_length=1000)] = None,
):
    try:
        rows, next_cursor = request.app.state.jobs.search(q.strip(), limit, cursor)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {
        "items": [
            {
                "job": get_adaptation_job(row.id, request),
                "id": row.id,
                "document_name": row.document_name or "Adaptation " + str(row.id)[:8],
                "profile_name": row.profile_snapshot.get("name"),
                "created_at": row.created_at,
            }
            for row in rows
        ],
        "next_cursor": next_cursor,
    }
