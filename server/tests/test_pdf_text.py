from io import BytesIO
from uuid import uuid4

import pytest
from docx import Document
from pdf_samples import build_pdf

from src.adapters.pdf_text import iter_pdf_pages
from src.adapters.word import InvalidDocument, WordFormatter
from src.domain.profiles import Profile


def test_extract_pdf_preserves_page_order_and_renders_editable_word(profile_settings):
    source = build_pdf(
        b"BT /F1 14 Tf 50 350 Td (Complete : _____) Tj ET",
        b"BT /F1 14 Tf 50 350 Td (Deuxieme page) Tj ET",
    )
    pages = list(iter_pdf_pages(source))
    assert pages == [("Complete : _____",), ("Deuxieme page",)]

    profile = Profile(id=uuid4(), **profile_settings)
    output = Document(BytesIO(WordFormatter().format_text_pages(pages, profile)))
    assert [paragraph.text for paragraph in output.paragraphs] == [
        "Complete : _____",
        "Deuxieme page",
    ]
    assert output.paragraphs[1].paragraph_format.page_break_before is True
    assert output.paragraphs[0].runs[0].font.size.pt == profile.font_size


@pytest.mark.parametrize(
    "source,message",
    [
        (b"incorrect", "PDF lisible"),
        (build_pdf(b""), "page 1"),
        (build_pdf(b"BT /F1 14 Tf (Texte) Tj ET 10 10 m 30 30 l S"), "visuels"),
        (build_pdf(b"", password="secret"), "chiffré"),
    ],
)
def test_rejects_pdf_outside_the_supported_text_subset(source, message):
    with pytest.raises(InvalidDocument, match=message):
        list(iter_pdf_pages(source))


def test_out_of_bounds_page_is_reported():
    with pytest.raises(InvalidDocument, match="page 3"):
        list(iter_pdf_pages(build_pdf(b""), selected_pages=(3,)))
