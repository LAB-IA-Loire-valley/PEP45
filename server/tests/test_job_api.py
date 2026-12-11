import json
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from docx.oxml.ns import qn
from fastapi.testclient import TestClient
from ocr_samples import build_illustrated_page, build_scan, build_vector_drawing_page
from pdf_samples import build_pdf
from sqlalchemy import delete

from src.adapters.database import build_engine
from src.adapters.jobs import jobs
from src.api.main import create_app
from src.domain.jobs import SourceFormat
from src.domain.ocr import OcrPage, OcrWord
from src.worker.main import process_next_job


@pytest.fixture
def job_app(database_url, tmp_path):
    yield create_app(database_url=database_url, storage_dir=tmp_path)
    engine = build_engine(database_url)
    with engine.begin() as connection:
        connection.execute(delete(jobs))
    engine.dispose()


def _docx() -> bytes:
    document = Document()
    document.add_paragraph("Complète : ______")
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def test_job_api_queues_tracks_and_downloads_a_docx(job_app, profile_settings):
    with TestClient(job_app) as client:
        profile_id = client.post("/profiles", json=profile_settings).json()["id"]
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile_id},
            files={"document": ("test.docx", _docx())},
        )
        assert response.status_code == 202
        url = response.headers["Location"]
        assert client.get(url).json()["status"] == "queued"
        assert client.get(f"{url}/result").status_code == 409

        assert (
            client.put(
                f"/profiles/{profile_id}", json={**profile_settings, "font_size": 30}
            ).status_code
            == 200
        )
        assert client.delete(f"/profiles/{profile_id}").status_code == 204
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)

        job = client.get(url).json()
        assert job["status"] == "succeeded"
        assert job["attempts"] == 1
        download = client.get(job["result_url"])
        assert download.status_code == 200
        assert "attachment" in download.headers["Content-Disposition"]
        paragraph = Document(BytesIO(download.content)).paragraphs[0]
        assert paragraph.text == "Complète : ______"
        assert paragraph.runs[0].font.size.pt == profile_settings["font_size"]


def test_job_api_returns_404_for_an_unknown_job(job_app):
    url = f"/adaptations/jobs/{uuid4()}"
    with TestClient(job_app) as client:
        assert client.get(url).status_code == 404
        assert client.get(f"{url}/result").status_code == 404


def test_two_uploads_create_independent_jobs(job_app, profile_settings):
    with TestClient(job_app) as client:
        profile_id = client.post("/profiles", json=profile_settings).json()["id"]
        urls = [
            client.post(
                "/adaptations/jobs",
                data={"profile_id": profile_id},
                files={"document": ("test.docx", _docx())},
            ).headers["Location"]
            for _ in range(2)
        ]
        assert len(set(urls)) == 2
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        statuses = sorted(client.get(url).json()["status"] for url in urls)
        assert statuses == ["queued", "succeeded"]
        assert client.get(f"/profiles/{profile_id}").status_code == 200
        client.delete(f"/profiles/{profile_id}")


@pytest.mark.parametrize("letter_spacing", [0, None])
def test_job_uses_a_temporary_profile_without_updating_the_saved_profile(
    job_app, profile_settings, letter_spacing
):
    with TestClient(job_app) as client:
        profile_id = client.post(
            "/profiles",
            json={**profile_settings, "letter_spacing": 3, "grayscale": True},
        ).json()["id"]
        response = client.post(
            "/adaptations/jobs",
            data={
                "profile_id": profile_id,
                "profile_overrides": json.dumps(
                    {
                        "font_size": 24,
                        "bold": False,
                        "uppercase": True,
                        "letter_spacing": letter_spacing,
                        "grayscale": False,
                        "preserve_script": True,
                        "box_source_bold": True,
                    }
                ),
            },
            files={"document": ("test.docx", _docx())},
        )
        assert response.status_code == 202
        job_id = UUID(response.json()["id"])
        snapshot = job_app.state.jobs.get(job_id).profile
        assert snapshot.font_size == 24
        assert snapshot.bold is False
        assert snapshot.uppercase is True
        assert snapshot.letter_spacing == letter_spacing
        assert snapshot.grayscale is False
        assert snapshot.preserve_script is True
        assert snapshot.box_source_bold is True
        assert snapshot.font == profile_settings["font"]
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        job = client.get(response.headers["Location"]).json()
        output = Document(BytesIO(client.get(job["result_url"]).content))
        assert output.paragraphs[0].runs[0].font.size.pt == 24
        assert output.paragraphs[0].runs[0].bold is None
        run = output.paragraphs[0].runs[0]
        assert run.font.all_caps is True
        spacing = run._element.rPr.find(qn("w:spacing"))
        if letter_spacing is None:
            assert spacing is None
        else:
            assert spacing.get(qn("w:val")) == "0"
        saved = client.get(f"/profiles/{profile_id}").json()
        assert saved["font_size"] == profile_settings["font_size"]
        assert saved["bold"] is True
        assert saved["uppercase"] is False
        assert saved["letter_spacing"] == 3
        assert saved["grayscale"] is True
        assert saved["preserve_script"] is False
        assert saved["box_source_bold"] is False
        client.delete(f"/profiles/{profile_id}")


@pytest.mark.parametrize(
    "overrides",
    [
        '{"name":"ne pas modifier"}',
        '{"font_size":40}',
        '{"bold":null}',
        '{"line_spacing":true}',
        '{"letter_spacing":6}',
        '{"uppercase":null}',
        "no json",
    ],
)
def test_job_rejects_invalid_temporary_profile_settings(
    job_app, profile_settings, overrides
):
    with TestClient(job_app) as client:
        profile_id = client.post("/profiles", json=profile_settings).json()["id"]
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile_id, "profile_overrides": overrides},
            files={"document": ("test.docx", _docx())},
        )
        assert response.status_code == 422
        client.delete(f"/profiles/{profile_id}")


@pytest.mark.parametrize(
    "source,expected_text",
    [
        (b"BT /F1 14 Tf 50 350 Td (Complete : _____) Tj ET", "Complete : _____"),
        (b"BT /F1 22 Tf 50 350 Td (Titre) Tj ET 10 10 m 30 30 l S", "Titre"),
    ],
)
def test_job_api_handles_simple_and_visual_pdfs(
    job_app, profile_settings, source, expected_text, tesseract_available
):
    with TestClient(job_app) as client:
        profile_id = client.post("/profiles", json=profile_settings).json()["id"]
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile_id},
            files={"document": ("test.pdf", build_pdf(source))},
        )
        assert response.status_code == 202
        url = response.headers["Location"]
        assert client.get(url).json()["source_format"] == "pdf"
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)

        job = client.get(url).json()
        assert job["status"] == "succeeded", job["error"]
        result = client.get(job["result_url"])
        assert result.status_code == 200
        doc = Document(BytesIO(result.content))
        paragraph = next(p for p in doc.paragraphs if p.text == expected_text)
        assert paragraph.runs[0].font.size.pt == profile_settings["font_size"]
        client.delete(f"/profiles/{profile_id}")


def test_preview_and_selected_pdf_pages_skip_an_unselected_visual_page(
    job_app, profile_settings
):
    source = build_pdf(
        b"10 10 m 30 30 l S",
        b"BT /F1 14 Tf 50 350 Td (Page deux) Tj ET",
        b"BT /F1 14 Tf 50 350 Td (Page trois) Tj ET",
    )
    with TestClient(job_app) as client:
        profile_id = client.post("/profiles", json=profile_settings).json()["id"]
        preview = client.post(
            "/adaptations/jobs/pdf-preview",
            data={"page": "2"},
            files={"document": ("test.pdf", source)},
        )
        assert preview.status_code == 200
        assert preview.json() == {
            "page_count": 3,
            "page": 2,
            "text": "Page deux",
            "limitation": None,
        }
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile_id, "pages": "3,2-3"},
            files={"document": ("test.pdf", source)},
        )
        assert response.status_code == 202
        assert response.json()["selected_pages"] == [2, 3]
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        job = client.get(response.headers["Location"]).json()
        assert job["selected_pages"] == [2, 3]
        assert job["status"] == "succeeded"
        result = client.get(job["result_url"])
        doc = Document(BytesIO(result.content))
        assert [p.text for p in doc.paragraphs] == ["Page deux", "Page trois"]
        client.delete(f"/profiles/{profile_id}")


@pytest.mark.parametrize("selection", ["0", "3-1", "1--2", "1-1000000000"])
def test_job_api_rejects_invalid_page_selection(job_app, profile_settings, selection):
    with TestClient(job_app) as client:
        profile_id = client.post("/profiles", json=profile_settings).json()["id"]
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile_id, "pages": selection},
            files={"document": ("test.pdf", build_pdf(b""))},
        )
        assert response.status_code == 422
        client.delete(f"/profiles/{profile_id}")


@pytest.mark.parametrize(
    "submitted,normalized",
    [
        ("978-0-000-00000-2", "9780000000002"),
        ("0 8044 2957 x", "080442957X"),
        ("96385074", "96385074"),
        ("9780000000003", None),
        ("bad reference", None),
    ],
)
def test_job_api_validates_and_persists_book_reference(
    job_app, profile_settings, submitted, normalized
):
    with TestClient(job_app) as client:
        profile_id = client.post("/profiles", json=profile_settings).json()["id"]
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile_id, "isbn_ean": submitted},
            files={"document": ("test.docx", _docx())},
        )
        if normalized is None:
            assert response.status_code == 422
        else:
            assert response.status_code == 202
            assert response.json()["isbn_ean"] == normalized
            url = response.headers["Location"]
            assert client.get(url).json()["isbn_ean"] == normalized
        client.delete(f"/profiles/{profile_id}")


def test_hybrid_pdf_recovers_the_scanned_exercise_once(
    job_app, profile_settings, tesseract_available
):
    with TestClient(job_app) as client:
        profile = client.post("/profiles", json=profile_settings).json()
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile["id"]},
            files={"document": ("hybride.pdf", build_scan(hybrid=True))},
        )
        assert response.status_code == 202
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        job = client.get(response.headers["Location"]).json()
        assert job["status"] == "succeeded", job["error"]
        result = client.get(job["result_url"])
        output = Document(BytesIO(result.content))
        text = "\n".join(p.text for p in output.paragraphs)
        assert text.count("Exercice de lecture") == 1
        assert "Complète la phrase." in text
        assert "OCR — page source" not in text
        assert "Le chat dort." in text
        client.delete(f"/profiles/{profile['id']}")


def test_scanned_page_exports_editable_text_without_reproducing_the_raw_page(
    job_app, profile_settings, tesseract_available
):
    with TestClient(job_app) as client:
        profile = client.post("/profiles", json=profile_settings).json()
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile["id"]},
            files={"document": ("page-scannée.pdf", build_scan(illustrated=True))},
        )
        assert response.status_code == 202
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        job = client.get(response.headers["Location"]).json()
        assert job["status"] == "succeeded", job["error"]
        output = Document(BytesIO(client.get(job["result_url"]).content))
        assert any(p.text == "Le chat dort." for p in output.paragraphs)
        assert not any("OCR — page source" in p.text for p in output.paragraphs)
        assert not output.inline_shapes
        assert not any(p.text.startswith("Visuel original") for p in output.paragraphs)
        client.delete(f"/profiles/{profile['id']}")


def test_one_request_recognizes_every_page_of_a_scanned_document(
    job_app, profile_settings, tesseract_available
):
    pdf = build_scan(page_count=11, blank_page=10)
    with TestClient(job_app) as client:
        profile = client.post("/profiles", json=profile_settings).json()
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile["id"]},
            files={"document": ("manuel.pdf", pdf)},
        )
        assert response.status_code == 202
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        job = client.get(response.headers["Location"]).json()
        assert job["status"] == "succeeded", job["error"]
        assert job["attempts"] == 1
        output = Document(BytesIO(client.get(job["result_url"]).content))
        paragraphs = [p.text for p in output.paragraphs]
        assert paragraphs == ["Complète la phrase.", "Le chat dort."] * 9 + [
            "",
            "Complète la phrase.",
            "Le chat dort.",
        ]
        page_starts = [
            p.text
            for p in output.paragraphs
            if p.paragraph_format.page_break_before is True
        ]
        assert page_starts == ["Complète la phrase."] * 8 + ["", "Complète la phrase."]
        assert not output.inline_shapes
        client.delete(f"/profiles/{profile['id']}")


def test_large_page_selection_and_text_are_processed_in_order(
    job_app, profile_settings
):
    streams = [
        f"BT /F1 14 Tf 50 350 Td (Page {number} {'a' * 9000}) Tj ET".encode()
        for number in range(1, 33)
    ]
    with TestClient(job_app) as client:
        profile = client.post("/profiles", json=profile_settings).json()
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile["id"], "pages": "31-32, 1-31"},
            files={"document": ("manuel.pdf", build_pdf(*streams))},
        )
        assert response.status_code == 202, response.json()
        assert response.json()["selected_pages"] == list(range(1, 33))
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        job = client.get(response.headers["Location"]).json()
        assert job["status"] == "succeeded", job["error"]
        output = Document(BytesIO(client.get(job["result_url"]).content))
        assert [p.text.split()[:2] for p in output.paragraphs] == [
            ["Page", str(number)] for number in range(1, 33)
        ]
        client.delete(f"/profiles/{profile['id']}")


def test_pdf_import_and_preview_can_exceed_the_docx_upload_limit(
    job_app, profile_settings, monkeypatch
):
    monkeypatch.setattr("src.api.adaptations.MAX_SOURCE_BYTES", 100)
    source = build_pdf(b"BT /F1 14 Tf 50 350 Td (Exemple) Tj ET")
    with TestClient(job_app) as client:
        profile = client.post("/profiles", json=profile_settings).json()
        files = {"document": ("manuel.pdf", source)}
        response = client.post(
            "/adaptations/jobs", data={"profile_id": profile["id"]}, files=files
        )
        assert response.status_code == 202, response.json()
        job_id = UUID(response.json()["id"])
        assert (
            job_app.state.job_files.source_path(job_id, SourceFormat.PDF).read_bytes()
            == source
        )
        preview = client.post("/adaptations/jobs/pdf-preview", files=files)
        assert preview.status_code == 200
        assert preview.json()["text"] == "Exemple"
        oversized_docx = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile["id"]},
            files={"document": ("exemple.docx", _docx())},
        )
        assert oversized_docx.status_code == 413
        client.delete(f"/profiles/{profile['id']}")


def test_uncertain_ocr_words_are_highlighted_in_the_word_export(
    job_app, profile_settings, monkeypatch
):
    def recognize(_source, number):
        return OcrPage(number, ((OcrWord("Texte", False), OcrWord("incertain", True)),))

    monkeypatch.setattr("src.adapters.ocr.recognize_pdf_page", recognize)
    with TestClient(job_app) as client:
        profile = client.post("/profiles", json=profile_settings).json()
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile["id"]},
            files={"document": ("test.pdf", build_scan())},
        )
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        job = client.get(response.headers["Location"]).json()
        assert job["status"] == "succeeded"
        output = Document(BytesIO(client.get(job["result_url"]).content))
        runs = [run for p in output.paragraphs for run in p.runs]
        uncertain = next(run for run in runs if run.text == "incertain")
        known = next(run for run in runs if run.text == "Texte")
        assert uncertain.font.highlight_color is WD_COLOR_INDEX.YELLOW
        assert known.font.highlight_color is None
        client.delete(f"/profiles/{profile['id']}")


def test_one_pdf_job_accepts_and_exports_the_explicit_range_of_400_pages(
    job_app, profile_settings, monkeypatch
):
    def recognize(_pdf, number):
        return OcrPage(number, ((OcrWord(f"Repère {number}", False),),))

    monkeypatch.setattr("src.adapters.ocr.recognize_pdf_page", recognize)
    source = build_pdf(*([b"10 10 m 30 30 l S"] * 400))
    with TestClient(job_app) as client:
        profile = client.post("/profiles", json=profile_settings).json()
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile["id"], "pages": "1-400"},
            files={"document": ("manuel.pdf", source)},
        )
        assert response.status_code == 202
        assert response.json()["selected_pages"] == list(range(1, 401))
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        job = client.get(response.headers["Location"]).json()
        assert job["status"] == "succeeded", job["error"]
        assert job["attempts"] == 1
        word = Document(BytesIO(client.get(job["result_url"]).content))
        assert [p.text for p in word.paragraphs if p.text.startswith("Repère ")] == [
            f"Repère {number}" for number in range(1, 401)
        ]
        client.delete(f"/profiles/{profile['id']}")


@pytest.mark.parametrize(
    ("source", "instruction", "question"),
    [
        (build_illustrated_page, "Observe le dessin", "Combien de sommets"),
        (build_vector_drawing_page, "Termine le dessin", "Compte les figures"),
    ],
)
def test_word_export_keeps_the_figure_between_its_instruction_and_question(
    job_app, profile_settings, tesseract_available, source, instruction, question
):
    with TestClient(job_app) as client:
        profile = client.post("/profiles", json=profile_settings).json()
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile["id"]},
            files={"document": ("figure.pdf", source())},
        )
        assert response.status_code == 202
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        job = client.get(response.headers["Location"]).json()
        assert job["status"] == "succeeded", job["error"]
        output = Document(BytesIO(client.get(job["result_url"]).content))
        assert len(output.inline_shapes) == 1
        paragraphs = output.paragraphs
        figure_index = next(
            i for i, p in enumerate(paragraphs) if p._element.xpath(".//w:drawing")
        )
        assert instruction in paragraphs[figure_index - 1].text
        assert question in paragraphs[figure_index + 1].text
        client.delete(f"/profiles/{profile['id']}")


def test_job_uses_a_local_page_review_before_the_word_export(
    job_app, profile_settings, tesseract_available
):
    from dataclasses import replace

    calls = []

    def review(image, page):
        assert image.startswith(b"\x89PNG")
        calls.append(page.number)
        words = page.lines[1]
        words = (*words[:-1], replace(words[-1], text="dort !"))
        return replace(page, lines=(page.lines[0], words))

    with TestClient(job_app) as client:
        profile = client.post("/profiles", json=profile_settings).json()
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile["id"]},
            files={"document": ("lecture.pdf", build_scan())},
        )
        assert response.status_code == 202
        assert process_next_job(
            job_app.state.jobs, job_app.state.job_files, review_pdf_page=review
        )
        job = client.get(response.headers["Location"]).json()
        assert job["status"] == "succeeded", job["error"]
        doc = Document(BytesIO(client.get(job["result_url"]).content))
        assert [p.text for p in doc.paragraphs] == [
            "Complète la phrase.",
            "Le chat dort !",
        ]
        assert calls == [1]
        client.delete(f"/profiles/{profile['id']}")
