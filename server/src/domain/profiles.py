from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator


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
    font: Literal["Arial", "Luciole", "Verdana"]
    font_size: Annotated[int, Field(strict=True, ge=14, le=36)]
    bold: Annotated[bool, Field(strict=True)]
    line_spacing: Literal[1, 1.5, 2]

    @field_validator("line_spacing", mode="before")
    @classmethod
    def require_number(cls, value: object) -> object:
        if type(value) not in (int, float):
            raise ValueError("L’interligne doit être un nombre.")
        return value


class Profile(ProfileSettings):
    id: UUID
