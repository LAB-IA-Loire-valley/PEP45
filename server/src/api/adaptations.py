from io import SEEK_END
from os import getenv
from pathlib import PurePath
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Form, HTTPException, Response, UploadFile

from src.adapters.word.formatter import (
    DOCX_MEDIA_TYPE,
    DocumentTooLarge,
    InvalidDocument,
    WordFormatter,
)
from src.api.profiles import Repository, require_profile
from src.domain.jobs import SourceFormat

router = APIRouter(prefix="/adaptations", tags=["adaptations"])
MIB = 1024 * 1024
MAX_SOURCE_BYTES = 10 * MIB
MAX_PDF_SOURCE_BYTES = int(getenv("PEP45_MAX_PDF_MIB", "256")) * MIB
if MAX_PDF_SOURCE_BYTES < MIB:
    raise ValueError("PEP45_MAX_PDF_MIB doit être un nombre entier positif.")


def upload_format(document: UploadFile) -> SourceFormat:
    extension = PurePath(document.filename or "").suffix.lower()
    try:
        source_format = (
            SourceFormat.XML if extension == ".zip" else SourceFormat(extension[1:])
        )
    except ValueError as error:
        raise HTTPException(
            415, "Choisissez un PDF, un DOCX ou un DTBook (XML ou ZIP)."
        ) from error
    validate_upload(document, source_format)
    return source_format


def validate_upload(document: UploadFile, source_format: SourceFormat) -> None:
    limit = (
        MAX_SOURCE_BYTES if source_format is SourceFormat.DOCX else MAX_PDF_SOURCE_BYTES
    )
    document.file.seek(0, SEEK_END)
    if document.file.tell() > limit:
        raise HTTPException(
            413,
            f"Le fichier {source_format.value.upper()} dépasse la taille maximale de {limit / MIB:g} Mio.",
        )
    document.file.seek(0)


@router.post(
    "/docx",
    response_class=Response,
    responses={
        200: {
            "content": {
                DOCX_MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}}
            }
        }
    },
)
def export_adapted_docx(
    profile_id: Annotated[UUID, Form()], document: UploadFile, repository: Repository
) -> Response:
    profile = require_profile(repository, profile_id)
    if PurePath(document.filename or "").suffix.lower() != ".docx":
        raise HTTPException(415, "Seuls les fichiers .docx sont pris en charge.")
    validate_upload(document, SourceFormat.DOCX)
    try:
        output = WordFormatter().format(document.file.read(), profile)
    except DocumentTooLarge as error:
        raise HTTPException(413, str(error)) from error
    except InvalidDocument as error:
        raise HTTPException(422, str(error)) from error

    return Response(
        output,
        media_type=DOCX_MEDIA_TYPE,
        headers={"Content-Disposition": 'attachment; filename="adaptation.docx"'},
    )
