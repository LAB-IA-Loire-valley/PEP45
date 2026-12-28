from io import BytesIO
from zipfile import ZipFile

import pytest
from docx import Document
from lxml import etree
from PIL import Image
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
