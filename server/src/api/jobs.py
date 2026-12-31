from pathlib import PurePath
from time import time
from typing import Annotated, Literal
from urllib.parse import quote
from uuid import UUID, uuid4

from docx import Document
from fastapi import APIRouter, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ValidationError
from pypdfium2 import PdfiumError

from src.adapters.dtbook.dtbook_export import export_dtbook
from src.adapters.exports.powerpoint import PPTX_MEDIA_TYPE, export_powerpoint
from src.adapters.pdf.pdf_text import preview_pdf_page
from src.adapters.review.document import (
    Review,
    image_of,
    pdf_page_count,
    render_document,
)
from src.adapters.storage.jobs import JobQueue
from src.adapters.word.formatter import (
    DOCX_MEDIA_TYPE,
    DocumentTooLarge,
    InvalidDocument,
)
from src.api.adaptations import upload_format, validate_upload
from src.api.profiles import Repository, require_profile
from src.domain.book_reference import normalize_book_reference
from src.domain.jobs import Job, JobStatus, SourceFormat, document_name
from src.domain.pdf_pages import parse_page_selection
from src.domain.profiles import ProfileOverrides, TranscriberNote

router = APIRouter(prefix="/adaptations/jobs", tags=["adaptations"])


class ProgressView(BaseModel):
    stage: str
    page: int | None = None
    started_at: float | None = None
    server_time: float = Field(default_factory=time)
    completed_pages: int | None = None
    total_pages: int | None = None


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
    final_pdf_available: bool = False
    review_pages: tuple[int, ...] = ()
    review_alerts: tuple[str, ...] = ()
    review_available: bool = False
    validated: bool = False
    progress: ProgressView | None = None
    duration_seconds: int | None = None


class PdfPreview(BaseModel):
    page_count: int
    page: int
    text: str | None
    limitation: str | None


class VisualPreview(BaseModel):
    preview_id: UUID
    page_count: int


def _require_job(queue: JobQueue, job_id: UUID) -> Job:
    job = queue.get(job_id)
    if job is None or job.target is not None:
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
    profile_overrides: Annotated[str | None, Form(max_length=8192)] = None,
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
    source_format = upload_format(document)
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
    job_id = uuid4()
    request.app.state.job_files.write_source(job_id, document.file, source_format)
    request.app.state.jobs.enqueue(
        job_id,
        profile,
        now=time(),
        source_format=source_format,
        selected_pages=selected_pages,
        isbn_ean=book_reference,
        document_name=document_name(document.filename),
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
    request: Request,
    document: UploadFile,
    page: Annotated[int, Form(ge=1)] = 1,
    visual: Annotated[bool, Form()] = False,
) -> PdfPreview | VisualPreview:
    if PurePath(document.filename or "").suffix.lower() != ".pdf":
        raise HTTPException(415, "L’aperçu accepte uniquement les PDF.")
    validate_upload(document, SourceFormat.PDF)
    if visual:
        files = request.app.state.job_files
        preview_id = uuid4()
        files.write_preview(preview_id, document.file)
        path = files.preview_path(preview_id)
        try:
            count = pdf_page_count(path)
            if not count:
                raise PdfiumError("PDF vide")
        except (PdfiumError, OSError, ValueError) as error:
            path.unlink(missing_ok=True)
            raise HTTPException(
                422, "Le PDF est illisible, vide ou protégé."
            ) from error
        return VisualPreview(preview_id=preview_id, page_count=count)
    try:
        page_count, text, limitation = preview_pdf_page(document.file, page)
    except DocumentTooLarge as error:
        raise HTTPException(413, str(error)) from error
    except InvalidDocument as error:
        raise HTTPException(422, str(error)) from error
    return PdfPreview(
        page_count=page_count, page=page, text=text, limitation=limitation
    )


@router.get("/pdf-preview/{preview_id}/{page}")
def preview_image(request: Request, preview_id: UUID, page: int) -> Response:
    files = request.app.state.job_files
    files.expire_previews()
    path = files.preview_path(preview_id)
    if not path.is_file():
        raise HTTPException(404, "L’aperçu a expiré. Ouvrez-le à nouveau.")
    try:
        image = image_of(path, page, size=1200)
    except (IndexError, FileNotFoundError) as error:
        raise HTTPException(404, "Page indisponible.") from error
    except (PdfiumError, OSError, ValueError) as error:
        raise HTTPException(422, "Impossible d’afficher cette page.") from error
    return Response(
        image, media_type="image/png", headers={"Cache-Control": "no-store"}
    )


@router.delete("/pdf-preview/{preview_id}", status_code=204)
def close_preview(request: Request, preview_id: UUID) -> Response:
    request.app.state.job_files.preview_path(preview_id).unlink(missing_ok=True)
    return Response(status_code=204)


@router.get("/{job_id}")
def get_adaptation_job(job_id: UUID, request: Request) -> JobView:
    job = _require_job(request.app.state.jobs, job_id)
    result_url = None
    state = None
    pdf_available = False
    final_pdf_available = False
    review_alerts = ()
    if job.status is JobStatus.SUCCEEDED and job.claim_id is not None:
        result_url = str(
            request.url_for("download_adaptation_result", job_id=job.id).path
        )
        review = Review(request.app.state.job_files.result_path(job.id, job.claim_id))
        state = review.state()
        final_pdf_available = review.final_pdf(state) is not None
        pdf_available = review.result(state).with_suffix(".pdf").is_file()
        if job.source_format is SourceFormat.XML:
            review_alerts = request.app.state.job_files.read_review_alerts(
                job.id, job.claim_id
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
        pdf_available=pdf_available,
        final_pdf_available=final_pdf_available,
        review_pages=tuple(
            int(n) for n in state["alerts"] if int(n) not in state["validated"]
        )
        if state and state["pages"]
        else job.review_pages,
        review_alerts=review_alerts,
        review_available=bool(state and state["pages"]),
        validated=bool(
            state
            and (
                len(state["pages"]) == len(state["validated"])
                if state["pages"]
                else final_pdf_available
            )
        ),
        progress=request.app.state.job_files.read_progress(job.id, job.claim_id)
        if job.status == JobStatus.RUNNING
        else None,
        duration_seconds=request.app.state.job_files.duration_seconds(
            job.id, job.claim_id
        )
        if job.status in (JobStatus.SUCCEEDED, JobStatus.FAILED)
        else None,
    )


@router.get(
    "/{job_id}/result",
    response_class=FileResponse,
    responses={
        200: {
            "content": {
                DOCX_MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}},
                "application/pdf": {"schema": {"type": "string", "format": "binary"}},
                "application/xml": {"schema": {"type": "string", "format": "binary"}},
                "application/zip": {"schema": {"type": "string", "format": "binary"}},
                PPTX_MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}},
            }
        }
    },
)
def download_adaptation_result(
    job_id: UUID,
    request: Request,
    format: Literal["docx", "pdf", "xml", "pptx"] = "docx",
    final: bool = False,
) -> Response:
    job = _require_job(request.app.state.jobs, job_id)
    if job.status is not JobStatus.SUCCEEDED or job.claim_id is None:
        raise HTTPException(409, "Le résultat n’est pas disponible.")
    path = request.app.state.job_files.result_path(job.id, job.claim_id)
    review = Review(path)
    state = review.state()
    path = review.result(state)
    if format == "pdf":
        pdf = review.final_pdf(state) if final else path.with_suffix(".pdf")
        if pdf is None:
            raise HTTPException(
                409, "Validez l’adaptation pour télécharger le PDF final."
            )
        if not pdf.is_file():
            raise HTTPException(404, "Le PDF de cette adaptation est indisponible.")
        return FileResponse(
            pdf,
            filename=job.download_name("pdf", final=final),
            media_type="application/pdf",
            headers={"Cache-Control": "no-store"},
        )
    if not path.is_file():
        raise HTTPException(503, "Le fichier résultat est indisponible.")
    if format in ("xml", "pptx"):
        headers = {"Cache-Control": "no-store"}
        try:
            document = Document(path)
            if format == "xml":
                extension, content = export_dtbook(document)
                media = f"application/{extension}"
            else:
                extension = "pptx"
                media = PPTX_MEDIA_TYPE
                content, overflow = export_powerpoint(document)
                if overflow:
                    headers["X-PEP-Overflow"] = ",".join(map(str, overflow))
        except (InvalidDocument, DocumentTooLarge) as error:
            raise HTTPException(422, str(error)) from error
        filename = job.download_name(extension)
        encoded = quote(filename)
        headers["Content-Disposition"] = (
            f'attachment; filename="{filename}"'
            if filename == encoded
            else f"attachment; filename*=utf-8''{encoded}"
        )
        return Response(content, media_type=media, headers=headers)
    return FileResponse(
        path, filename=job.download_name("docx"), media_type=DOCX_MEDIA_TYPE
    )


@router.post("/{job_id}/validate-pdf")
def validate_pdf_result(job_id: UUID, request: Request) -> JobView:
    job = _require_job(request.app.state.jobs, job_id)
    if job.status is not JobStatus.SUCCEEDED or job.claim_id is None:
        raise HTTPException(409, "Le résultat n’est pas disponible.")
    review = Review(request.app.state.job_files.result_path(job.id, job.claim_id))
    try:
        with review.lock():
            state = review.state()
            if (
                state
                and state["pages"]
                and set(state["validated"]) != set(state["pages"])
            ):
                raise HTTPException(409, "Validez les pages dans l’éditeur.")
            result = review.result(state)
            if not result.is_file():
                raise HTTPException(503, "Le fichier résultat est indisponible.")
            if not result.with_suffix(".pdf").is_file():
                if state and state["pages"]:
                    review.inspect(state, review.profile(state, job.profile))
                else:
                    aids = job.profile.reading_aids
                    render_document(
                        result,
                        job.profile.font,
                        arcs=bool(aids and aids.arcs),
                        lines=aids.lines if aids else None,
                        double_a5=job.profile.page_layout == "double_a5",
                        grayscale=job.profile.grayscale,
                        preserve_source=bool(aids and aids.preserve_source),
                    )
            if not result.with_suffix(".pdf").is_file():
                raise HTTPException(503, "Le PDF de cette adaptation est indisponible.")
            state = state or dict(pages=[], validated=[], file=None)
            state["final_file"] = state["file"]
            review.publish(state)
    except BlockingIOError as error:
        raise HTTPException(
            409, "Enregistrement en cours. Réessayez la validation."
        ) from error
    return get_adaptation_job(job_id, request)


class ReviewChange(BaseModel):
    revision: str
    approved: bool = Field(alias="validate")
    transcriber_note: TranscriberNote | None = None
    settings: ProfileOverrides | None = None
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
    job, review, state = _review_context(request, job_id, number)
    return review.view(state, number, job.profile)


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
    job, review, _ = _review_context(request, job_id, number)
    try:
        with review.lock():
            return _save_review_change(job, review, number, change)
    except BlockingIOError as exc:
        raise HTTPException(
            409, "Enregistrement en cours. Rechargez la relecture."
        ) from exc


def _save_review_change(job, review, number, change):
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
    current = review.profile(state, job.profile).model_dump(mode="json")
    proposed = (
        change.settings.model_dump(mode="json", exclude_unset=True)
        if change.settings
        else {}
    )
    if "transcriber_note" in change.model_fields_set:
        proposed["transcriber_note"] = change.transcriber_note
    note = proposed.pop("transcriber_note", current["transcriber_note"]) or None
    if (
        proposed.get("simplify_instructions", current["simplify_instructions"])
        != current["simplify_instructions"]
    ):
        raise HTTPException(
            422, "La reformulation des consignes se règle au moment de l’import."
        )
    changed = {key: value for key, value in proposed.items() if current[key] != value}
    note_changed = note != (current["transcriber_note"] or None)
    if change.settings is not None and not (
        changed or note_changed or change.edits or change.approved
    ):
        return review.view(state, number, job.profile)
    if note_changed:
        state["transcriber_note"] = note
    if changed:
        state.setdefault("settings", {}).update(changed)
    try:
        review.update(
            state,
            number,
            change.edits,
            change.approved,
            job.profile,
            note_changed=note_changed,
            settings_changed=bool(
                changed or (note_changed and change.settings is not None)
            ),
        )
    except InvalidDocument as error:
        raise HTTPException(422, str(error)) from error
    return review.view(state, number, job.profile)


@router.get("/{job_id}/source-thumbnail")
def source_thumbnail(
    request: Request,
    job_id: UUID,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=96, le=1500)] = 1500,
):
    job = _require_job(request.app.state.jobs, job_id)
    if job.source_format != SourceFormat.PDF:
        raise HTTPException(415, "L’aperçu est disponible pour les PDF.")
    source = request.app.state.job_files.source_path(job_id, SourceFormat.PDF)
    try:
        return Response(
            image_of(source, page, size=size),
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
