from uuid import uuid4

import pytest
from sqlalchemy import delete

from src.adapters.storage.job_files import JobFiles
from src.adapters.storage.jobs import jobs


@pytest.fixture(autouse=True)
def isolate_jobs(client):
    yield
    with client.app.state.jobs.engine.begin() as conn:
        conn.execute(delete(jobs))


def test_fonts_catalogue_is_sorted_and_has_builtin_fonts(client):
    response = client.get("/fonts")
    assert response.status_code == 200
    fonts = response.json()
    assert {"Arial", "Luciole", "Verdana"} <= {f["family"] for f in fonts}
    assert all(type(f["installed"]) is bool for f in fonts)
    assert fonts == sorted(fonts, key=lambda f: f["family"].casefold())


def test_profile_accepts_local_font_names_and_rejects_control_characters(
    client, profile_settings
):
    response = client.post(
        "/profiles", json={**profile_settings, "font": "DejaVu Sans Condensed"}
    )
    assert response.status_code == 201
    assert (
        client.get(response.headers["Location"]).json()["font"]
        == "DejaVu Sans Condensed"
    )
    response = client.post(
        "/profiles", json={**profile_settings, "font": "Arial\nBogus"}
    )
    assert response.status_code == 422


def test_progress_is_isolated_by_attempt_and_written_atomically(tmp_path):
    files = JobFiles(tmp_path)
    job, first, second = uuid4(), uuid4(), uuid4()
    files.write_progress(job, first, "ocr", 4)
    assert files.read_progress(job, first) == {"stage": "ocr", "page": 4}
    assert files.read_progress(job, second) is None
    files.write_progress(job, first, "vision", 4)
    assert files.read_progress(job, first)["stage"] == "vision"


def test_worker_reports_actual_reader_calls(
    client, profile_settings, tmp_path, monkeypatch
):
    from io import BytesIO

    from docx import Document
    from ocr_samples import build_scan

    from src.domain.ocr import OcrPage, OcrParagraph, OcrWord
    from src.worker.main import process_next_job

    settings = {**profile_settings, "simplify_instructions": True}
    profile = client.post("/profiles", json=settings).json()
    files = JobFiles(tmp_path)
    client.app.state.job_files = files
    response = client.post(
        "/adaptations/jobs",
        data={"profile_id": profile["id"]},
        files={"document": ("scan.pdf", build_scan())},
    )
    events = []
    original = files.write_progress

    def record(*args, **kwargs):
        events.append(args[2])
        original(*args, **kwargs)

    monkeypatch.setattr(files, "write_progress", record)

    def surya(image, number, width):
        return OcrPage(
            number,
            ((OcrWord("Lis.", False),),),
            paragraphs=(OcrParagraph((OcrWord("Lis.", False),), "instruction"),),
        )

    process_next_job(
        client.app.state.jobs,
        files,
        read_surya=surya,
        review_pdf_layout=lambda _, p: p,
        adapt_pdf_text=lambda p: p,
    )
    state = client.get(response.headers["Location"]).json()
    assert state["status"] == "succeeded"
    assert (
        events.index("ocr")
        < events.index("vision")
        < events.index("language")
        < events.index("composition")
        < events.index("preview")
    )
    assert state["progress"] is None
    assert state["duration_seconds"] >= 0
    assert (
        Document(BytesIO(client.get(state["result_url"]).content)).paragraphs[0].text
        == "Lis."
    )


def test_selected_pages_count_only_completed_pages_and_keep_the_duration(
    client, profile_settings, tmp_path, monkeypatch
):
    from ocr_samples import build_scan

    from src.domain.ocr import OcrPage, OcrWord
    from src.worker.main import process_next_job

    files = JobFiles(tmp_path)
    client.app.state.job_files = files
    profile = client.post("/profiles", json=profile_settings).json()
    response = client.post(
        "/adaptations/jobs",
        data={"profile_id": profile["id"], "pages": "1,3"},
        files={"document": ("manuel.pdf", build_scan(page_count=3))},
    )
    url = response.headers["Location"]
    before = client.get(url).json()
    snapshots = []

    def read_page(image, number, width):
        snapshots.append(client.get(url).json()["progress"])
        return OcrPage(number, ((OcrWord("Lis.", False),),))

    def render(*args, **kwargs):
        snapshots.append(client.get(url).json()["progress"])
        return (["Lis.", "Lis."], "")

    monkeypatch.setattr("src.adapters.review.document.render_document", render)
    process_next_job(client.app.state.jobs, files, now=100, read_surya=read_page)
    assert before["progress"] is None
    assert before["duration_seconds"] is None
    assert [
        (p["stage"], p["page"], p["completed_pages"], p["total_pages"])
        for p in snapshots
    ] == [("ocr", 1, 0, 2), ("ocr", 3, 1, 2), ("preview", None, 2, 2)]
    assert all(p["started_at"] == 100 for p in snapshots)
    assert all(p["server_time"] >= p["started_at"] for p in snapshots)
    result = client.get(url).json()
    assert result["status"] == "succeeded"
    assert result["duration_seconds"] >= 0
    assert client.get(url).json()["duration_seconds"] == result["duration_seconds"]


def test_source_thumbnail_is_available_before_result_and_checks_page(
    client, profile_settings, tmp_path
):
    from pdf_samples import build_pdf

    client.app.state.job_files = JobFiles(tmp_path)
    profile = client.post("/profiles", json=profile_settings).json()
    response = client.post(
        "/adaptations/jobs",
        data={"profile_id": profile["id"]},
        files={
            "document": ("one.pdf", build_pdf(b"BT /F1 14 Tf 40 350 Td (Lis.) Tj ET"))
        },
    )
    url = response.headers["Location"] + "/source-thumbnail"
    assert client.get(url).content.startswith(b"\x89PNG")
    assert client.get(url + "?page=2").status_code == 404
    assert client.get(url + "?page=0").status_code == 422
