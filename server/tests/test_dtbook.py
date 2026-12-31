from io import BytesIO
from zipfile import ZipFile

import pytest
from PIL import Image

from src.adapters.word.formatter import InvalidDocument, WordFormatter
from src.domain.profiles import ProfileSettings

DTBOOK = b"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE dtbook SYSTEM "http://www.daisy.org/z3986/2005/dtbook-2005-3.dtd">
<dtbook xmlns="http://www.daisy.org/z3986/2005/dtbook/" version="2005-3">
<head><meta name="dc:Title" content="Livre de recette"/></head>
<book><bodymatter><level1><h1>Titre du chapitre</h1><pagenum>12</pagenum>
<p>Voici <strong>un exemple</strong> de lecture.</p>
<list type="ol"><li>Recopie le titre.</li></list>
<table><caption>Les mesures</caption><tbody><tr><th>Objet</th><th>Taille</th></tr>
<tr><td>Stylo</td><td>12 cm</td></tr></tbody></table>
</level1></bodymatter></book></dtbook>"""


def test_dtbook_import_keeps_structure_and_text():
    from src.adapters.dtbook.reader import read_dtbook

    doc = read_dtbook(DTBOOK)
    assert doc.paragraphs[0].style.name == "Heading 1"
    assert doc.paragraphs[1].text == "Page source 12"
    assert doc.paragraphs[2].text == "Voici un exemple de lecture."
    assert doc.paragraphs[2].runs[1].bold
    assert doc.paragraphs[3].style.name == "List Number"
    assert doc.tables[0].cell(1, 1).text == "12 cm"
    caption = doc.paragraphs[4]
    assert caption.text == "Les mesures"
    assert caption.paragraph_format.keep_with_next is True


def test_zip_resolves_figures_next_to_dtbook_without_extraction(profile_settings):
    from docx import Document

    from src.adapters.dtbook.reader import read_dtbook

    document = DTBOOK.replace(
        b"</level1>",
        b'<imggroup><img src="../images/cercle.png" alt="Cercle"/><caption>Figure A</caption></imggroup></level1>',
    )
    png = BytesIO()
    Image.new("RGB", (800, 600), "white").save(png, format="PNG")
    payload = BytesIO()
    with ZipFile(payload, "w") as archive:
        archive.writestr("texte/manuel.xml", document)
        archive.writestr("images/cercle.png", png.getvalue())
    imported = read_dtbook(payload.getvalue())
    output = WordFormatter().format_document(
        imported, ProfileSettings(**profile_settings, page_layout="double_a5")
    )
    doc = Document(BytesIO(output))
    assert len(doc.inline_shapes) == 1
    assert doc.inline_shapes[0]._inline.docPr.get("descr") == "Cercle"
    assert "Figure A" in [p.text for p in doc.paragraphs]


def test_non_dtbook_xml_is_reported_as_unsupported():
    from src.adapters.dtbook.reader import read_dtbook

    with pytest.raises(InvalidDocument, match="DTBook"):
        read_dtbook(b"<catalog><title>Title</title></catalog>")


def _zip_members(**members):
    payload = BytesIO()
    with ZipFile(payload, "w") as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    return payload.getvalue()


@pytest.mark.parametrize(
    ("xml", "message"),
    [
        (b"<dtbook>", "Le document XML est illisible"),
        (DTBOOK.replace(b'version="2005-3"', b'version="2005-2"'), "version XML"),
    ],
)
def test_single_xml_zip_reports_the_same_error_as_the_xml(xml, message):
    from src.adapters.dtbook.reader import read_dtbook

    for source in (xml, _zip_members(**{"livre.xml": xml})):
        with pytest.raises(InvalidDocument, match=message):
            read_dtbook(source)


def test_zip_selects_one_dtbook_among_auxiliary_xml():
    from src.adapters.dtbook.reader import read_dtbook

    result = read_dtbook(
        _zip_members(**{"livre.xml": DTBOOK, "notice.xml": b"<notice/>"})
    )
    assert result.paragraphs[0].text == "Titre du chapitre"
    with pytest.raises(InvalidDocument, match="un seul livre XML"):
        read_dtbook(_zip_members(**{"livre.xml": DTBOOK, "autre.xml": DTBOOK}))


@pytest.mark.parametrize(
    ("reference", "message"),
    [
        ("images/cercle.png", "L’image « cercle.png » manque"),
        ("https://example.test/cercle.png", "images incluses dans son archive"),
    ],
)
def test_zip_explains_why_a_referenced_image_cannot_be_read(reference, message):
    from src.adapters.dtbook.reader import read_dtbook

    xml = DTBOOK.replace(b"</level1>", f'<img src="{reference}"/></level1>'.encode())
    with pytest.raises(InvalidDocument, match=message):
        read_dtbook(_zip_members(**{"livre.xml": xml}))
