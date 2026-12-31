from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    field_validator,
)

from src.domain.reading import ReadingAids

Font = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=120,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
PageLayout = Literal[
    "portrait", "landscape", "double_a5", "a3_portrait", "a3_landscape"
]
ExerciseLimit = Annotated[int, Field(strict=True, ge=2, le=6)]
FontSize = Annotated[int, Field(strict=True, ge=14, le=36)]
LetterSpacing = Annotated[int, Field(strict=True, ge=0, le=5)]
TableBorderWidth = Annotated[float, Field(strict=True, ge=0.5, le=2, multiple_of=0.5)]
SourceEmphasis = Literal["bold", "underline"]
EmphasisRendering = Literal["preserve", "box", "underline", "black_highlight"]

TranscriberNote = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        max_length=3000,
        pattern=r"^[^\x00-\x08\x0b\x0c\x0e-\x1f]*$",
    ),
]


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
    bold: StrictBool
    line_spacing: LineSpacing
    uppercase: StrictBool = False
    letter_spacing: LetterSpacing | None = None
    grayscale: StrictBool = False
    preserve_script: StrictBool = False
    box_source_bold: StrictBool = False
    source_bold_emphasis: EmphasisRendering | None = None
    source_underline_emphasis: EmphasisRendering = "preserve"
    heading_font_size: FontSize | None = None
    page_layout: PageLayout | None = None
    max_exercises_per_page: ExerciseLimit | None = None
    fit_tables: StrictBool = False
    table_border_width: TableBorderWidth | None = None
    reading_aids: ReadingAids | None = None
    transcriber_note: TranscriberNote | None = None
    black_title_banner: StrictBool = False
    simplify_instructions: StrictBool = False

    @property
    def bold_emphasis(self) -> EmphasisRendering:
        return self.source_bold_emphasis or (
            "box" if self.box_source_bold else "preserve"
        )

    @property
    def replaces_source_emphasis(self) -> bool:
        return (
            self.bold_emphasis != "preserve"
            or self.source_underline_emphasis != "preserve"
        )


class ProfileOverrides(BaseModel):
    model_config = ConfigDict(extra="forbid")

    font: Font | None = None
    font_size: FontSize | None = None
    bold: StrictBool | None = None
    line_spacing: LineSpacing | None = None
    uppercase: StrictBool | None = None
    letter_spacing: LetterSpacing | None = None
    grayscale: StrictBool | None = None
    preserve_script: StrictBool | None = None
    box_source_bold: StrictBool | None = None
    source_bold_emphasis: EmphasisRendering | None = None
    source_underline_emphasis: EmphasisRendering | None = None
    heading_font_size: FontSize | None = None
    page_layout: PageLayout | None = None
    max_exercises_per_page: ExerciseLimit | None = None
    fit_tables: StrictBool | None = None
    table_border_width: TableBorderWidth | None = None
    reading_aids: ReadingAids | None = None
    transcriber_note: TranscriberNote | None = None
    black_title_banner: StrictBool | None = None
    simplify_instructions: StrictBool | None = None

    @field_validator(
        "font",
        "font_size",
        "bold",
        "line_spacing",
        "uppercase",
        "grayscale",
        "preserve_script",
        "box_source_bold",
        "source_underline_emphasis",
        "fit_tables",
        "black_title_banner",
        "simplify_instructions",
        mode="before",
    )
    @classmethod
    def reject_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("Omettez les réglages à reprendre du profil.")
        return value


class Profile(ProfileSettings):
    id: UUID
