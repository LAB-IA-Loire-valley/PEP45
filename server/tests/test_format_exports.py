from io import BytesIO
from zipfile import ZipFile

import pytest
from docx import Document
from lxml import etree
from PIL import Image
from pptx import Presentation
from sqlalchemy import delete

from src.adapters.dtbook.reader import DTBOOK_NAMESPACE, read_dtbook
from src.adapters.storage.jobs import jobs
from src.worker.main import process_next_job


@pytest.fixture(autouse=True)
def isolate_jobs(client, tmp_path, monkeypatch):
    client.app.state.job_files.root = tmp_path
    monkeypatch.setattr("src.worker.main.render_document", lambda *a, **kw: ([], ""))
    yield
    with client.app.state.jobs.engine.begin() as conn:
        conn.execute(delete(jobs))


def _source(*, illustrated):
    document = Document()
    document.add_heading("Les mesures", level=1)
    document.add_paragraph("1. Calcule la contenance.")
    if illustrated:
        image = BytesIO()
        Image.new("RGB", (80, 40), "blue").save(image, "PNG")
        shape = document.add_picture(BytesIO(image.getvalue()))
        shape._inline.docPr.set("descr", "Un verre")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).merge(table.cell(0, 1)).text = "Quantité"
    table.cell(1, 0).text = "20 cL"
    table.cell(1, 1).text = "2 L"
    document.add_paragraph("2. Entoure la réponse.")
    document.add_paragraph("A & B")
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def _adapt(client, profile_settings, source):
    profile = client.post("/profiles", json=profile_settings).json()
    job = client.post(
        "/adaptations/jobs",
        data={"profile_id": profile["id"]},
        files={"document": ("exercice.docx", source)},
    )
    assert job.status_code == 202
    app = client.app.state
    assert process_next_job(app.jobs, app.job_files)
    return job.json()["id"]


def test_xml_download_is_a_reimportable_dtbook(client, profile_settings):
    job = _adapt(client, profile_settings, _source(illustrated=False))
    result = client.get(f"/adaptations/jobs/{job}/result?format=xml")
    assert result.status_code == 200
    assert result.headers["content-type"] == "application/xml"
    root = etree.fromstring(result.content)
    assert root.tag == f"{{{DTBOOK_NAMESPACE}}}dtbook"
    assert root.get("version") == "2005-3"
    document = read_dtbook(result.content)
    assert document.paragraphs[-1].text == "A & B"
    assert document.tables[0].cell(0, 1).text == "Quantité"
    assert document.tables[0].cell(1, 0).text == "20 cL"


def test_xml_download_packages_images_with_alt_text(client, profile_settings):
    job = _adapt(client, profile_settings, _source(illustrated=True))
    result = client.get(f"/adaptations/jobs/{job}/result?format=xml")
    assert result.status_code == 200
    assert result.headers["content-type"] == "application/zip"
    assert "exercice.zip" in result.headers["content-disposition"]
    with ZipFile(BytesIO(result.content)) as archive:
        root = etree.fromstring(archive.read("livre.xml"))
        picture = root.find(".//{*}img")
        assert picture.get("alt") == "Un verre"
        assert picture.get("src") in archive.namelist()
    assert len(read_dtbook(result.content).inline_shapes) == 1


def test_presentation_keeps_each_exercise_and_its_editable_supports(
    client, profile_settings
):
    job = _adapt(client, profile_settings, _source(illustrated=True))
    result = client.get(f"/adaptations/jobs/{job}/result?format=pptx")
    assert result.status_code == 200
    assert "exercice.pptx" in result.headers["content-disposition"]
    slides = Presentation(BytesIO(result.content)).slides
    assert len(slides) == 2
    first, second = slides
    assert any(
        "Calcule" in shape.text for shape in first.shapes if shape.has_text_frame
    )
    assert any(
        shape.has_table and shape.table.cell(1, 0).text == "20 cL"
        for shape in first.shapes
    )
    assert any(shape.shape_type == 13 for shape in first.shapes)
    assert any(
        "Entoure" in shape.text for shape in second.shapes if shape.has_text_frame
    )
    assert not any(shape.has_table for shape in second.shapes)
    assert "X-PEP-Overflow" not in result.headers


def test_long_exercise_stays_on_one_slide_with_a_warning(client, profile_settings):
    document = Document()
    document.add_paragraph("1. Recopie les phrases.")
    document.add_paragraph("Une phrase. " * 180)
    output = BytesIO()
    document.save(output)
    job = _adapt(client, profile_settings, output.getvalue())
    result = client.get(f"/adaptations/jobs/{job}/result?format=pptx")
    assert result.status_code == 200
    assert result.headers["X-PEP-Overflow"] == "1"
    slides = Presentation(BytesIO(result.content)).slides
    assert len(slides) == 1
    assert "débordement" in slides[0].notes_slide.notes_text_frame.text.lower()
    assert any(
        shape.text.count("Une phrase.") == 180
        for shape in slides[0].shapes
        if shape.has_text_frame
    )


def test_illustrated_exercise_uses_two_columns_before_reporting_overflow(
    client, profile_settings
):
    document = Document()
    document.add_paragraph("1. Calcule la contenance.")
    for label in ("Un verre", "Une carafe"):
        image = BytesIO()
        Image.new("RGB", (440, 280), "blue").save(image, "PNG")
        document.add_picture(BytesIO(image.getvalue()))
        document.add_paragraph(label, style="Caption")
    output = BytesIO()
    document.save(output)
    job = _adapt(client, profile_settings, output.getvalue())
    result = client.get(f"/adaptations/jobs/{job}/result?format=pptx")
    assert "X-PEP-Overflow" not in result.headers
    pptx = Presentation(BytesIO(result.content))
    assert len(pptx.slides) == 1
    shapes = pptx.slides[0].shapes
    assert all(shape.top + shape.height <= pptx.slide_height for shape in shapes)
    assert len([shape for shape in shapes if shape.shape_type == 13]) == 2


def test_export_preserves_an_image_inside_a_table_and_its_caption(
    client, profile_settings
):
    document = Document()
    document.add_paragraph("1. Observe les objets.")
    document.add_paragraph("Les objets", style="Caption")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Une balle"
    image = BytesIO()
    Image.new("RGB", (80, 80), "blue").save(image, "PNG")
    table.cell(0, 1).paragraphs[0].add_run().add_picture(BytesIO(image.getvalue()))
    output = BytesIO()
    document.save(output)
    job = _adapt(client, profile_settings, output.getvalue())
    base = f"/adaptations/jobs/{job}/result?format="
    archive = client.get(base + "xml").content
    with ZipFile(BytesIO(archive)) as source:
        xml = etree.fromstring(source.read("livre.xml"))
        assert "".join(xml.find(".//{*}table/{*}caption").itertext()) == "Les objets"
    assert len(read_dtbook(archive).inline_shapes) == 1
    slide = Presentation(BytesIO(client.get(base + "pptx").content)).slides[0]
    assert any(shape.shape_type == 13 for shape in slide.shapes)
