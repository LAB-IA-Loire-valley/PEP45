from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from src.adapters.reading.reading_aids import (
    ReadingAnalysisUnavailable,
    preview_annotations,
)
from src.adapters.storage.profiles import ProfileRepository
from src.domain.profiles import Profile, ProfileSettings
from src.domain.reading import ReadingAids

router = APIRouter(prefix="/profiles", tags=["profiles"])


def get_repository(request: Request) -> ProfileRepository:
    return request.app.state.profiles


Repository = Annotated[ProfileRepository, Depends(get_repository)]


def require_profile(repository: ProfileRepository, profile_id: UUID) -> Profile:
    profile = repository.get(profile_id)
    if profile is None:
        raise HTTPException(404, "Profil introuvable.")
    return profile


@router.get("")
def list_profiles(
    repository: Repository, limit: Annotated[int | None, Query(ge=1, le=50)] = None
) -> list[Profile]:
    return repository.list(limit)


@router.post("", status_code=201)
def create_profile(
    settings: ProfileSettings, repository: Repository, response: Response
) -> Profile:
    profile = repository.create(settings)
    response.headers["Location"] = f"/profiles/{profile.id}"
    return profile


@router.get("/search")
def search_profiles(
    repository: Repository,
    q: Annotated[str, Query(max_length=120)] = "",
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    cursor: Annotated[str | None, Query(max_length=1000)] = None,
):
    try:
        return repository.search(q.strip(), limit, cursor)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class ReadingPreviewRequest(BaseModel):
    text: Annotated[str, Field(max_length=180)]
    aids: ReadingAids
    grayscale: bool = False


@router.post("/reading-preview")
def preview_reading(request: ReadingPreviewRequest):
    try:
        return preview_annotations(request.text, request.aids, request.grayscale)
    except ReadingAnalysisUnavailable as error:
        raise HTTPException(503, str(error)) from error


@router.get("/{profile_id}")
def get_profile(profile_id: UUID, repository: Repository) -> Profile:
    return require_profile(repository, profile_id)


@router.put("/{profile_id}")
def replace_profile(
    profile_id: UUID, settings: ProfileSettings, repository: Repository
) -> Profile:
    profile = repository.replace(profile_id, settings)
    if profile is None:
        raise HTTPException(404, "Profil introuvable.")
    return profile


@router.delete("/{profile_id}", status_code=204)
def delete_profile(profile_id: UUID, repository: Repository) -> Response:
    if not repository.delete(profile_id):
        raise HTTPException(404, "Profil introuvable.")
    return Response(status_code=204)
