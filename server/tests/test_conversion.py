from io import BytesIO
from uuid import UUID

import pytest
from docx import Document
from ocr_samples import build_scan
from pdf_samples import build_pdf
from PIL import Image
from pptx import Presentation
from pypdf import PdfReader, PdfWriter
from sqlalchemy import delete

from src.adapters.dtbook.reader import read_dtbook
from src.adapters.storage.jobs import jobs
from src.worker.main import process_next_job


@pytest.fixture(autouse=True)
def isolate_jobs(client, tmp_path):
    client.app.state.job_files.root = tmp_path
    yield
    with client.app.state.jobs.engine.begin() as conn:
        conn.execute(delete(jobs))


def _convert(client, name, content, target, **readers):
    response = client.post(
        "/conversions", data={"target": target}, files={"document": (name, content)}
    )
    assert response.status_code == 202
    path = response.headers["location"]
    assert client.get(path).json()["status"] == "queued"
    assert client.get(path + "/result").status_code == 409
    app = client.app.state
    job_id = UUID(response.json()["id"])
    assert app.jobs.get(job_id).profile is None
    assert client.get(f"/adaptations/jobs/{job_id}").status_code == 404
    assert process_next_job(app.jobs, app.job_files, **readers)
    state = client.get(path).json()
    assert state["status"] == "succeeded", state
    assert state["target"] == target
    assert client.get("/adaptations/jobs").json()["items"] == []
    result = client.get(state["result_url"])
    assert result.status_code == 200
    return result


def test_word_to_dtbook_without_adaptation(client):
    doc = Document()
    doc.add_paragraph("Recopie cette consigne telle quelle.")
    source = BytesIO()
    doc.save(source)
    result = _convert(client, "Leçon 1.docx", source.getvalue(), "xml")
    assert "Le%C3%A7on%201.xml" in result.headers["content-disposition"]
    assert (
        read_dtbook(result.content).paragraphs[0].text
        == "Recopie cette consigne telle quelle."
    )


def test_conversion_recovers_the_file_names_and_duration_after_reload(client):
    doc = Document()
    image = BytesIO()
    Image.new("RGB", (40, 20), "blue").save(image, "PNG")
    doc.add_picture(image)
    source = BytesIO()
    doc.save(source)
    response = client.post(
        "/conversions",
        data={"target": "xml"},
        files={"document": ("Leçon 1.docx", source.getvalue())},
    )
    url = response.headers["location"]
    queued = client.get(url).json()
    assert queued["document_name"] == "Leçon 1.docx"
    assert queued["source_format"] == "docx"
    assert queued["duration_seconds"] is None
    app = client.app.state
    assert process_next_job(app.jobs, app.job_files)
    result = client.get(url).json()
    assert result["result_name"] == "Leçon 1.zip"
    assert result["duration_seconds"] >= 0
    assert result["progress"] is None
    assert client.get(result["result_url"]).status_code == 200


def test_dtbook_to_powerpoint_keeps_exercises(client):
    xml = b'<dtbook version="2005-3"><book><bodymatter><level><p>1. Calcule.</p><p>2. Relie.</p></level></bodymatter></book></dtbook>'
    result = _convert(client, "livre.xml", xml, "pptx")
    slides = Presentation(BytesIO(result.content)).slides
    assert len(slides) == 2
    assert "1. Calcule." in slides[0].shapes[0].text


def test_pdf_to_word_preserves_pages_without_adaptation_footer(client):
    source = build_pdf(
        b"BT /F1 14 Tf 40 350 Td (Premiere page.) Tj ET",
        b"BT /F1 14 Tf 40 350 Td (Seconde page.) Tj ET",
    )
    result = _convert(client, "source.pdf", source, "docx")
    doc = Document(BytesIO(result.content))
    assert [p.text for p in doc.paragraphs if p.text] == [
        "Premiere page.",
        "Seconde page.",
    ]
    assert len(doc.sections) == 2
    assert not doc.sections[0].footer.paragraphs[0].text


def test_conversion_rejects_unsupported_input_and_format(client):
    for name, target in [("document.pptx", "pdf"), ("document.pdf", "txt")]:
        result = client.post(
            "/conversions", data={"target": target}, files={"document": (name, b"data")}
        )
        assert result.status_code in (415, 422)


def test_word_conversion_follows_the_orientation_of_each_source_page(client):
    reader = PdfReader(
        BytesIO(
            build_pdf(
                b"BT /F1 14 Tf 40 350 Td (Recto) Tj ET",
                b"BT /F1 14 Tf 40 350 Td (Verso) Tj ET",
            )
        )
    )
    reader.pages[0].mediabox.upper_right = (400, 600)
    reader.pages[1].mediabox.upper_right = (600, 400)
    writer = PdfWriter()
    writer.append(reader)
    source = BytesIO()
    writer.write(source)
    result = _convert(client, "livre.pdf", source.getvalue(), "docx")
    first, second = Document(BytesIO(result.content)).sections
    assert first.page_height > first.page_width
    assert second.page_width > second.page_height


def test_scans_require_surya_and_vision_and_skip_rewriting(client):
    calls = []
    snapshots = []

    def surya(image, page, width):
        from src.domain.ocr import OcrPage, OcrWord

        calls.append("surya")
        with client.app.state.jobs.engine.connect() as conn:
            job_id = conn.execute(jobs.select()).one().id
        snapshots.append(client.get(f"/conversions/{job_id}").json()["progress"])
        return OcrPage(page, ((OcrWord("Complète la phrase.", False),),))

    def vision(image, page):
        calls.append("vision")
        return page

    def rewrite(page):
        pytest.fail("A conversion must not rewrite instructions")

    result = _convert(
        client,
        "scan.pdf",
        build_scan(),
        "docx",
        read_surya=surya,
        review_pdf_layout=vision,
        adapt_pdf_text=rewrite,
    )
    assert calls == ["surya", "vision"]
    progress = snapshots[0]
    assert progress["server_time"] >= progress["started_at"]
    assert (progress["completed_pages"], progress["total_pages"]) == (0, 1)
    assert Document(BytesIO(result.content)).paragraphs[0].text == "Complète la phrase."
