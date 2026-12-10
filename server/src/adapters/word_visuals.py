from io import BytesIO

from docx.document import Document
from docx.shared import Emu, Pt

from src.domain.ocr import SourceVisual
from src.domain.profiles import ProfileSettings


def append_source_visual(
    document: Document,
    page_number: int,
    visual: SourceVisual,
    settings: ProfileSettings,
) -> None:
    caption = document.add_paragraph(f"Visuel original — page source {page_number}")
    caption.paragraph_format.page_break_before = True
    caption.paragraph_format.keep_with_next = True

    section = document.sections[-1]
    width = section.page_width - section.left_margin - section.right_margin
    caption_space = Pt(12 + 3 * settings.font_size * settings.line_spacing)
    height = (
        section.page_height - section.top_margin - section.bottom_margin - caption_space
    )
    fitted_width = Emu(min(width, int(height * visual.width / visual.height)))
    picture = document.add_picture(BytesIO(visual.jpeg), width=fitted_width)
    picture._inline.docPr.set(
        "descr", f"Visuel original de la page source {page_number} du PDF"
    )
