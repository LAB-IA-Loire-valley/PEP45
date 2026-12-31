from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    model_validator,
)

Color = Annotated[str, StringConstraints(pattern=r"^[0-9A-Fa-f]{6}$")]
Sound = Literal[
    "a",
    "ɑ",
    "e",
    "ɛ",
    "ə",
    "i",
    "o",
    "ɔ",
    "u",
    "y",
    "ø",
    "œ",
    "ɑ̃",
    "ɛ̃",
    "ɔ̃",
    "œ̃",
    "p",
    "b",
    "t",
    "d",
    "k",
    "g",
    "f",
    "v",
    "s",
    "z",
    "ʃ",
    "ʒ",
    "m",
    "n",
    "ɲ",
    "ŋ",
    "l",
    "ʁ",
    "j",
    "w",
    "ɥ",
    "ks",
    "gz",
]


class PhonemeMark(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sound: Sound
    color: Color | None = None
    style: Literal["bold", "underline"] | None = None

    @model_validator(mode="after")
    def require_mark(self):
        if self.color is None and self.style is None:
            raise ValueError("Choisissez une couleur ou un style pour le phonème.")
        return self


class LineMarking(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["color", "highlight"]
    palette: Annotated[list[Color], Field(min_length=1, max_length=6)]
    cadence: Annotated[int, Field(strict=True, ge=1, le=3)] = 1


class ReadingAids(BaseModel):
    model_config = ConfigDict(extra="forbid")

    color_mode: Literal["off", "words", "syllables"] = "off"
    palette: Annotated[list[Color], Field(min_length=1, max_length=6)] = Field(
        default_factory=lambda: ["AA2030", "24558D"]
    )
    cadence: Annotated[int, Field(strict=True, ge=1, le=3)] = 1
    lines: LineMarking | None = None
    arcs: StrictBool = False
    arc_color: Color = "24558D"
    silent_color: Color | None = None
    preserve_source: StrictBool = False
    phonemes: Annotated[list[PhonemeMark], Field(max_length=40)] = Field(
        default_factory=list
    )

    @model_validator(mode="after")
    def unique_sounds(self):
        if len({item.sound for item in self.phonemes}) != len(self.phonemes):
            raise ValueError("Configurez chaque phonème une seule fois.")
        return self
