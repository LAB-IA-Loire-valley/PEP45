from uuid import uuid4

from src.adapters.storage.job_files import JobFiles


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

    def record(*args):
        events.append(args[2])
        original(*args)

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
    assert (
        Document(BytesIO(client.get(state["result_url"]).content)).paragraphs[0].text
        == "Lis."
    )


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
