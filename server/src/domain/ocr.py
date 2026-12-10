from dataclasses import dataclass


@dataclass(frozen=True)
class SourceBox:
    """Bounds in pixels on the rendered source page, from its top left."""

    left: int
    top: int
    right: int
    bottom: int

    def contains(self, other: "SourceBox") -> bool:
        return (
            self.left <= other.left <= other.right <= self.right
            and self.top <= other.top <= other.bottom <= self.bottom
        )

    def overlaps(self, other: "SourceBox") -> bool:
        return (
            self.left < other.right
            and other.left < self.right
            and self.top < other.bottom
            and other.top < self.bottom
        )


@dataclass(frozen=True)
class OcrWord:
    text: str
    uncertain: bool
    box: SourceBox | None = None


@dataclass(frozen=True)
class SourceFigure:
    box: SourceBox
    png: bytes
    width_points: float


@dataclass(frozen=True)
class SourceVisual:
    jpeg: bytes
    width: int
    height: int


@dataclass(frozen=True)
class OcrPage:
    number: int
    lines: tuple[tuple[OcrWord, ...], ...]
    figures: tuple[SourceFigure, ...] = ()
    source_visual: SourceVisual | None = None


class OcrError(ValueError):
    """Local recognition could not produce a usable result."""
