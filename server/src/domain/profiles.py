from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
)

Font = Literal["Arial", "Luciole", "Verdana"]
FontSize = Annotated[int, Field(strict=True, ge=14, le=36)]
Bold = Annotated[bool, Field(strict=True)]


def _require_number(value: object) -> object:
    if type(value) not in (int, float):
        raise ValueError("L’interligne doit être un nombre.")
    return value


LineSpacing = Annotated[Literal[1, 1.5, 2], BeforeValidator(_require_number)]


class ProfileSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
    ]
    author: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
        ]
        | None
    ) = None
    font: Font
    font_size: FontSize
    bold: Bold
    line_spacing: LineSpacing


class ProfileOverrides(BaseModel):
    model_config = ConfigDict(extra="forbid")

    font: Font | None = None
    font_size: FontSize | None = None
    bold: Bold | None = None
    line_spacing: LineSpacing | None = None

    @field_validator("*", mode="before")
    @classmethod
    def reject_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("Omettez les réglages à reprendre du profil.")
        return value


class Profile(ProfileSettings):
    id: UUID
