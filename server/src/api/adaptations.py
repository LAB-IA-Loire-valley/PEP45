from pathlib import PurePath
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Form, HTTPException, Response, UploadFile

from src.adapters.word import (
    DOCX_MEDIA_TYPE,
    DocumentTooLarge,
    InvalidDocument,
    WordFormatter,
)
from src.api.profiles import Repository, require_profile

router = APIRouter(prefix="/adaptations", tags=["adaptations"])
MAX_SOURCE_BYTES = 10 * 1024 * 1024


def read_docx(document: UploadFile) -> bytes:
    if PurePath(document.filename or "").suffix.lower() != ".docx":
        raise HTTPException(415, "Seuls les fichiers .docx sont pris en charge.")
    source = document.file.read(MAX_SOURCE_BYTES + 1)
    if len(source) > MAX_SOURCE_BYTES:
        raise HTTPException(413, "Le fichier DOCX dépasse la taille maximale.")
    return source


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
    source = read_docx(document)
    try:
        output = WordFormatter().format(source, profile)
    except DocumentTooLarge as error:
        raise HTTPException(413, str(error)) from error
    except InvalidDocument as error:
        raise HTTPException(422, str(error)) from error

    return Response(
        output,
        media_type=DOCX_MEDIA_TYPE,
        headers={"Content-Disposition": 'attachment; filename="adaptation.docx"'},
    )
