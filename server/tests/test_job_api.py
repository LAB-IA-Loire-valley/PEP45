import json
from dataclasses import replace
from io import BytesIO
from uuid import UUID, uuid4
from zipfile import ZipFile

import pytest
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_COLOR_INDEX
from docx.oxml.ns import qn
from fastapi.testclient import TestClient
from ocr_samples import build_illustrated_page, build_scan, build_vector_drawing_page
from pdf_samples import build_pdf
from PIL import Image, ImageDraw
from sqlalchemy import delete

from src.adapters.ai.ollama_text import OllamaInstructionAdapter
from src.adapters.ai.ollama_vision import OllamaPageReviewer
from src.adapters.storage.database import build_engine
from src.adapters.storage.jobs import jobs
from src.api.main import create_app
from src.domain.jobs import SourceFormat
from src.domain.ocr import OcrPage, OcrParagraph, OcrTable, OcrWord
from src.worker.main import process_next_job


def test_pdf_pedagogical_marks_survive_worker_and_regeneration(
    job_app, profile_settings, monkeypatch
):
    pdf = build_pdf(
        b"BT /F1 14 Tf 40 350 Td (Recopie les mots en gras.) Tj ET\n"
        b"BT /F1 14 Tf 40 320 Td (Le ) Tj /F2 14 Tf (chat) Tj /F1 14 Tf ( dort.) Tj ET",
        b"BT /F1 14 Tf 40 350 Td (Entoure les mots soulign\\351s.) Tj ET\n"
        b"BT /F1 14 Tf 40 320 Td (Le chien dort.) Tj ET\n"
        b"0.6 w 58 317.8 m 90 317.8 l S",
        b"BT /F1 14 Tf 40 350 Td (Recopie les mots en gras.) Tj ET\n"
        b"BT /F2 14 Tf 40 320 Td (Tout est en gras.) Tj ET",
    )
    monkeypatch.setattr(
        "src.adapters.review.document.render_document",
        lambda *a, **k: (["", "", ""], None),
    )
    with TestClient(job_app) as client:
        profile = client.post(
            "/profiles",
            json={
                **profile_settings,
                "source_bold_emphasis": "box",
                "source_underline_emphasis": "black_highlight",
            },
        )
        assert profile.status_code == 201
        job = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile.json()["id"]},
            files={"document": ("repères.pdf", pdf)},
        )
        url = job.headers["Location"]
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        assert client.get(url).json()["status"] == "succeeded"
        output = Document(BytesIO(client.get(f"{url}/result").content))
        sentences = [p.text for p in output.paragraphs]
        assert "Recopie les mots encadrés." in sentences
        assert "Entoure les mots surlignés en noir." in sentences
        assert "Recopie les mots en gras." in sentences
        assert output.element.xpath(".//w:r[w:rPr/w:bdr]/w:t")[0].text == "chat"
        assert (
            output.element.xpath('.//w:r[w:rPr/w:shd[@w:fill="000000"]]/w:t')[0].text
            == "chien"
        )
        third = client.get(f"{url}/review/3").json()
        assert any("Repères pédagogiques" in alert for alert in third["alerts"])

        edited = client.put(
            f"{url}/review/3",
            json={
                "revision": third["revision"],
                "validate": False,
                "edits": {},
                "settings": {"source_bold_emphasis": "underline"},
            },
        )
        assert edited.status_code == 200
        updated = Document(BytesIO(client.get(f"{url}/result").content))
        assert "Recopie les mots soulignés." in [p.text for p in updated.paragraphs]
        assert not updated.element.xpath(".//w:rPr/w:bdr")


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


def test_review_signals_an_ambiguous_table_after_regeneration(
    job_app, profile_settings, monkeypatch
):
    source = build_pdf(b"40 300 m 80 300 l S")
    table = OcrTable(
        cells=tuple(
            tuple((OcrWord(word, False),) for word in row)
            for row in (
                ("éléphant", "rhinocéros", "papillon", "hippopotame", "léopard"),
                ("jardiner", "travailler", "construire", "dessiner", "comprendre"),
            )
        ),
        column_widths=(1, 1, 1, 1, 1),
    )
    monkeypatch.setattr(
        "src.adapters.pdf.ocr.recognize_pdf_page",
        lambda _pdf, number, **_: OcrPage(number, (), paragraphs=(table,)),
    )

    def render(*_args, source_pages, **_kwargs):
        source_pages[1] = [1]
        return [""], None

    monkeypatch.setattr("src.adapters.review.document.render_document", render)
    with TestClient(job_app) as client:
        profile = client.post(
            "/profiles",
            json={
                **profile_settings,
                "font_size": 24,
                "page_layout": "double_a5",
                "fit_tables": False,
            },
        )
        assert profile.status_code == 201
        job = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile.json()["id"]},
            files={"document": ("tableau.pdf", source)},
        )
        url = job.headers["Location"]
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        before = client.get(f"{url}/review/1").json()
        assert not before["alerts"]
        after = client.put(
            f"{url}/review/1",
            json={
                "revision": before["revision"],
                "validate": False,
                "edits": {},
                "settings": {"fit_tables": True},
            },
        )
        assert after.status_code == 200
        assert any("Tableau" in alert for alert in after.json()["alerts"])
        docx = Document(BytesIO(client.get(f"{url}/result").content))
        assert len(docx.tables) == 1
        assert "hippopotame" in docx.tables[0].cell(0, 3).text
        restored = client.put(
            f"{url}/review/1",
            json={
                "revision": after.json()["revision"],
                "validate": False,
                "edits": {},
                "settings": {"fit_tables": False},
            },
        )
        assert restored.status_code == 200
        assert not restored.json()["alerts"]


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
        assert "test.docx" in download.headers["Content-Disposition"]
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


def test_visual_preview_serves_scanned_pages_without_creating_a_job(job_app):
    with TestClient(job_app) as client:
        base = "/adaptations/jobs/pdf-preview"
        preview = client.post(
            base,
            data={"visual": "true"},
            files={"document": ("scan.pdf", build_scan(page_count=2))},
        )
        assert preview.status_code == 200
        data = preview.json()
        assert data["page_count"] == 2
        url = base + "/" + data["preview_id"]
        for page in [1, 2]:
            result = client.get(f"{url}/{page}")
            assert result.status_code == 200
            assert result.headers["content-type"] == "image/png"
            assert "no-store" in result.headers["cache-control"]
            with Image.open(BytesIO(result.content)) as image:
                assert image.getextrema()[0][0] < 255
        assert client.get(url + "/3").status_code == 404
        assert client.get("/adaptations/jobs").json()["items"] == []
        assert client.delete(url).status_code == 204
        assert client.get(url + "/1").status_code == 404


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
        assert [p.text for p in doc.paragraphs if p.text] == ["Page deux", "Page trois"]
        assert [s.footer.paragraphs[0].text.split("  •")[0] for s in doc.sections] == [
            "Source PDF 2",
            "Source PDF 3",
        ]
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
        assert len(output.sections) == 11
        paragraphs = [
            p.text for p in output.paragraphs if not p._p.xpath("./w:pPr/w:sectPr")
        ]
        assert paragraphs == ["Complète la phrase.", "Le chat dort."] * 9 + [
            "",
            "Complète la phrase.",
            "Le chat dort.",
        ]
        assert all(
            section.start_type == WD_SECTION.NEW_PAGE for section in output.sections[1:]
        )
        assert [
            section.footer.paragraphs[0].text.split("  •")[0]
            for section in output.sections
        ] == [f"Source PDF {number}" for number in range(1, 12)]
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
        assert [p.text.split()[:2] for p in output.paragraphs if p.text] == [
            ["Page", str(number)] for number in range(1, 33)
        ]
        assert len(output.sections) == 32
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
    def recognize(_source, number, **_options):
        return OcrPage(number, ((OcrWord("Texte", False), OcrWord("incertain", True)),))

    monkeypatch.setattr("src.adapters.pdf.ocr.recognize_pdf_page", recognize)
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
    def recognize(_pdf, number, **_options):
        return OcrPage(number, ((OcrWord(f"Repère {number}", False),),))

    monkeypatch.setattr("src.adapters.pdf.ocr.recognize_pdf_page", recognize)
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
    calls = []

    def review(image, page):
        assert image.startswith(b"\x89PNG")
        calls.append(page.number)
        words = page.lines[1]
        words = (*words[:-1], replace(words[-1], text="dort !"))
        return replace(page, lines=(page.lines[0], words))

    def review_layout(_image, page):
        return replace(page, needs_layout_review=True)

    with TestClient(job_app) as client:
        profile = client.post("/profiles", json=profile_settings).json()
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile["id"]},
            files={"document": ("lecture.pdf", build_scan())},
        )
        assert response.status_code == 202
        assert process_next_job(
            job_app.state.jobs,
            job_app.state.job_files,
            review_pdf_page=review,
            review_pdf_layout=review_layout,
        )
        job = client.get(response.headers["Location"]).json()
        assert job["status"] == "succeeded", job["error"]
        assert job["review_pages"] == [1]
        doc = Document(BytesIO(client.get(job["result_url"]).content))
        assert [p.text for p in doc.paragraphs] == [
            "Complète la phrase.",
            "Le chat dort !",
        ]
        assert calls == [1]
        client.delete(f"/profiles/{profile['id']}")


@pytest.mark.parametrize("enabled", [False, True])
def test_native_pdf_runs_vision_then_text_for_opted_in_profile(
    job_app, profile_settings, enabled
):
    calls = []
    original = "Tu dois entourer les 3 mots : ___"
    source = build_pdf(f"BT /F1 14 Tf 50 350 Td ({original}) Tj ET".encode())

    def surya(*_):
        pytest.fail("OCR called for native text")

    def vision(_image, page):
        calls.append("vision")
        blocks = tuple(replace(block, role="instruction") for block in page.paragraphs)
        return replace(page, paragraphs=blocks)

    def text_model(page):
        calls.append("texte")
        assert page.paragraphs[0].role == "instruction"
        return replace(
            page,
            paragraphs=(
                OcrParagraph(
                    (OcrWord("Entoure les 3 mots : ___", False),), "instruction"
                ),
            ),
        )

    with TestClient(job_app) as client:
        profile = client.post(
            "/profiles", json={**profile_settings, "simplify_instructions": enabled}
        )
        assert profile.status_code == 201
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile.json()["id"]},
            files={"document": ("natif.pdf", source)},
        )
        assert response.status_code == 202
        assert process_next_job(
            job_app.state.jobs,
            job_app.state.job_files,
            read_surya=surya,
            review_pdf_layout=vision,
            adapt_pdf_text=text_model,
        )
        task = client.get(response.headers["Location"]).json()
        assert task["status"] == "succeeded", task
        output = Document(BytesIO(client.get(task["result_url"]).content))
        assert output.paragraphs[0].text == (
            "Entoure les 3 mots : ___" if enabled else original
        )
        assert calls == (["vision", "texte"] if enabled else [])


def test_review_changes_only_the_selected_page_and_rejects_stale_edits(
    job_app, profile_settings
):
    with TestClient(job_app) as client:
        profile = client.post("/profiles", json=profile_settings).json()
        source = build_pdf(
            b"BT /F1 14 Tf 50 350 Td (Alpha) Tj ET",
            b"BT /F1 14 Tf 50 350 Td (Beta) Tj ET",
        )
        url = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile["id"]},
            files={"document": ("two.pdf", source)},
        ).headers["Location"]
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        assert client.get(url).json()["review_available"]
        assert client.get(url + "/review/3").status_code == 404
        assert client.get(url + "/review/1/source").content.startswith(b"\x89PNG")
        before = client.get(url + "/review/1").json()
        assert before["blocks"][0]["text"] == "Alpha"
        update = {
            "revision": before["revision"],
            "edits": {"0": "Entoure 8."},
            "validate": True,
        }
        edited = client.put(url + "/review/1", json=update)
        assert edited.status_code == 200, edited.text
        assert edited.json()["validated"] == [1]
        assert client.put(url + "/review/1", json=update).status_code == 409
        doc = Document(BytesIO(client.get(url + "/result").content))
        assert [p.text for p in doc.paragraphs if p.text] == ["Entoure 8.", "Beta"]
        second = client.get(url + "/review/2").json()
        assert (
            client.put(
                url + "/review/2",
                json={"revision": second["revision"], "edits": {}, "validate": True},
            ).status_code
            == 200
        )
        assert client.get(url).json()["validated"]
        assert (
            client.put(
                url + "/review/2",
                json={
                    "revision": second["revision"],
                    "edits": {"0": "Autre"},
                    "validate": False,
                },
            ).status_code
            == 409
        )
        client.delete("/profiles/" + profile["id"])


def test_render_detects_split_exercise():
    from src.adapters.review import document as review

    assert review.split_exercise(
        "Mon chat a 3 jouets. Combien lui reste-t-il ?",
        ["Mon chat a 3 jouets.", "Combien lui reste-t-il ?"],
    )
    assert not review.split_exercise("Deux billes.", ["Deux billes."])


def test_text_only_columns_trigger_layout_without_simplifying(
    job_app, profile_settings
):
    calls = []
    source = build_pdf(b"""
        BT /F1 11 Tf 20 360 Td (PROBLEME 1) Tj ET
        BT /F1 11 Tf 220 360 Td (PROBLEME 2) Tj ET
        BT /F1 11 Tf 20 335 Td (Lina a 45 cartes.) Tj ET
        BT /F1 11 Tf 220 335 Td (Paul a 9 cubes.) Tj ET
        BT /F1 11 Tf 20 312 Td (Combien en reste-t-il ?) Tj ET
        BT /F1 11 Tf 220 312 Td (Combien en a-t-il ?) Tj ET
    """)

    def layout(image, number, width):
        calls.append(number)
        return OcrPage(number, ())

    with TestClient(job_app) as client:
        profile = client.post("/profiles", json=profile_settings).json()
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile["id"]},
            files={"document": ("columns.pdf", source)},
        )
        assert process_next_job(
            job_app.state.jobs, job_app.state.job_files, read_surya=layout
        )
        assert client.get(response.headers["Location"]).json()["status"] == "succeeded"
        assert calls == [1]


@pytest.mark.parametrize(
    "reading_aids",
    [
        {"arcs": True},
        {"lines": {"mode": "highlight", "palette": ["FFEE66"], "cadence": 2}},
    ],
)
def test_docx_with_paginated_reading_aids_exposes_pdf_download(
    job_app, profile_settings, monkeypatch, reading_aids
):
    from pypdf import PdfWriter

    def render(path, font, *, arcs, lines, double_a5, grayscale):
        assert arcs == reading_aids.get("arcs", False)
        assert font == profile_settings["font"]
        assert (lines.model_dump() if lines else None) == reading_aids.get("lines")
        assert double_a5 and not grayscale
        writer = PdfWriter()
        writer.add_blank_page(842, 595)
        writer.write(path.with_suffix(".pdf"))
        return [""], ""

    monkeypatch.setattr("src.worker.main.render_document", render)
    with TestClient(job_app) as client:
        profile = client.post(
            "/profiles",
            json={
                **profile_settings,
                "page_layout": "double_a5",
                "reading_aids": reading_aids,
            },
        ).json()
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile["id"]},
            files={"document": ("test.docx", _docx())},
        )
        url = response.headers["Location"]
        assert client.get(url + "/result?format=pdf").status_code == 409
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        job = client.get(url).json()
        assert job["status"] == "succeeded"
        assert job["pdf_available"]
        pdf = client.get(job["result_url"] + "?format=pdf")
        assert pdf.headers["content-type"] == "application/pdf"
        assert pdf.content.startswith(b"%PDF-")
        assert client.get(job["result_url"]).content.startswith(b"PK")


def test_approved_pdf_keeps_the_validated_version_during_new_revisions(
    job_app, profile_settings, monkeypatch
):
    from pypdf import PdfReader

    def render(path, font, **_settings):
        doc = Document(path)
        content = " ".join(p.text for p in doc.paragraphs)
        stream = f"BT /F1 14 Tf 50 350 Td ({content}) Tj ET".encode("cp1252")
        path.with_suffix(".pdf").write_bytes(build_pdf(stream))
        return [content], ""

    monkeypatch.setattr("src.adapters.review.document.render_document", render)
    with TestClient(job_app) as client:
        profile = client.post(
            "/profiles",
            json={**profile_settings, "transcriber_note": "Note du profil."},
        ).json()
        source = build_pdf(b"BT /F1 14 Tf 50 350 Td (Alpha) Tj ET")
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile["id"]},
            files={"document": ("alpha.pdf", source)},
        )
        url = response.headers["Location"]
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        final = url + "/result?format=pdf&final=true"
        assert client.get(final).status_code == 409
        before = client.get(url + "/review/1").json()
        assert before["transcriber_note"] == "Note du profil."
        reviewed = client.put(
            url + "/review/1",
            json={
                "revision": before["revision"],
                "validate": True,
                "edits": {},
                "transcriber_note": "Note validee.",
            },
        )
        assert reviewed.status_code == 200
        assert client.get(url).json()["final_pdf_available"]
        sealed = client.get(final)
        assert sealed.status_code == 200
        assert (
            "Note validee."
            in PdfReader(BytesIO(sealed.content)).pages[0].extract_text()
        )
        newer = client.put(
            url + "/review/1",
            json={
                "revision": reviewed.json()["revision"],
                "validate": False,
                "edits": {"0": "Beta"},
                "transcriber_note": None,
            },
        )
        assert newer.status_code == 200
        assert client.get(final).content == sealed.content
        draft = client.get(url + "/result?format=pdf")
        assert "Beta" in PdfReader(BytesIO(draft.content)).pages[0].extract_text()
        assert (
            "Note validee."
            not in PdfReader(BytesIO(draft.content)).pages[0].extract_text()
        )


def test_dtbook_job_can_export_its_approved_pdf_with_a_personal_note(
    job_app, profile_settings, monkeypatch
):
    def render(path, font, **_settings):
        doc = Document(path)
        content = " ".join(p.text for p in doc.paragraphs)
        assert "Une note pour ce livre." in content
        path.with_suffix(".pdf").write_bytes(
            build_pdf(b"BT /F1 14 Tf 50 350 Td (Titre) Tj ET")
        )
        return [content], ""

    monkeypatch.setattr("src.worker.main.render_document", render)
    with TestClient(job_app) as client:
        profile = client.post(
            "/profiles",
            json={**profile_settings, "transcriber_note": "Note du profil."},
        ).json()
        xml = b'<dtbook version="2005-3" xmlns="http://www.daisy.org/z3986/2005/dtbook/"><book><bodymatter><level1><h1>Titre</h1><p>Texte source.</p></level1></bodymatter></book></dtbook>'
        upload = client.post(
            "/adaptations/jobs",
            data={
                "profile_id": profile["id"],
                "profile_overrides": json.dumps(
                    {"transcriber_note": "Une note pour ce livre."}
                ),
            },
            files={"document": ("livre.xml", xml)},
        )
        assert upload.status_code == 202, upload.text
        url = upload.headers["Location"]
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        job = client.get(url).json()
        assert (
            job["source_format"] == "xml"
            and job["status"] == "succeeded"
            and job["pdf_available"]
        )
        assert not job["final_pdf_available"]
        assert client.get(url + "/result?format=pdf&final=true").status_code == 409
        approved = client.post(url + "/validate-pdf")
        assert approved.status_code == 200, approved.text
        assert approved.json()["final_pdf_available"]
        pdf = client.get(url + "/result?format=pdf&final=true")
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


def _dtbook_exercise_zip(*, described=False, include_image=True, grouped=False):
    description = ' alt="Un trait gradué"' if described else ""
    caption = "<caption>Figure A</caption>" if described or grouped else ""
    figure = f'<img src="../images/cercle.png"{description}/>'
    media = f"{caption}{figure}{figure}" if grouped else f"{figure}{caption}"
    xml = f"""<dtbook version="2005-3" xmlns="http://www.daisy.org/z3986/2005/dtbook/">
    <book><bodymatter><level1><h1>Titre</h1><pagenum>12</pagenum>
    <p>Tu dois entourer 12 cm.</p>
    <imggroup>{media}</imggroup>
    <p>Tu dois entourer <strong>15 cm.</strong></p><p>Le texte reste en place.</p>
    <table><tr><th>Mesure</th></tr><tr><td>12 cm</td></tr></table>
    </level1></bodymatter></book></dtbook>"""
    payload = BytesIO()
    with ZipFile(payload, "w") as archive:
        archive.writestr("texte/livre.xml", xml)
        if include_image:
            picture = Image.new("RGBA", (320, 160), (0, 0, 0, 0))
            ImageDraw.Draw(picture).text((40, 60), "12 cm", fill="black")
            png = BytesIO()
            picture.save(png, format="PNG")
            archive.writestr("images/cercle.png", png.getvalue())
    return payload.getvalue()


@pytest.mark.parametrize(
    ("simplify", "described", "proposal", "expected", "grouped"),
    [
        (True, False, "Entoure 12 cm.", "Entoure 12 cm.", False),
        (True, False, "Entoure 13 cm.", "Tu dois entourer 12 cm.", False),
        (False, True, None, "Tu dois entourer 12 cm.", False),
        (False, False, None, "Tu dois entourer 12 cm.", True),
    ],
)
def test_dtbook_routes_only_eligible_content_to_models(
    job_app,
    profile_settings,
    monkeypatch,
    simplify,
    described,
    proposal,
    expected,
    grouped,
):
    calls = []

    def render(path, font, **_settings):
        path.with_suffix(".pdf").write_bytes(build_pdf(b""))
        return ["Titre"], ""

    def recognize(image, page, width):
        calls.append("surya")
        assert image.startswith(b"\x89PNG") and width > 0
        with Image.open(BytesIO(image)) as raster:
            assert raster.getpixel((0, 0)) == (255, 255, 255)
        return OcrPage(page, ((OcrWord("12 cm", False),),))

    def look(payload):
        calls.append("vision")
        assert payload["images"]
        assert '"consigne": "Tu dois entourer 12 cm."' in payload["prompt"]
        assert '"texte_ocr": "12 cm"' in payload["prompt"]
        return '{"confirmee": false}'

    def propose(payload):
        calls.append("texte")
        assert '"texte": "Tu dois entourer 12 cm."' in payload["prompt"]
        assert "15 cm" not in payload["prompt"]
        return json.dumps({"consignes": [{"bloc": 1, "texte": proposal}]})

    monkeypatch.setattr("src.worker.main.render_document", render)
    monkeypatch.setattr("src.adapters.ai.ollama_vision._generate", look)
    source = _dtbook_exercise_zip(described=described, grouped=grouped)
    with TestClient(job_app) as client:
        profile = client.post(
            "/profiles", json={**profile_settings, "simplify_instructions": simplify}
        ).json()
        upload = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile["id"]},
            files={"document": ("livre.zip", source)},
        )
        assert upload.status_code == 202, upload.text
        url = upload.headers["Location"]
        assert process_next_job(
            job_app.state.jobs,
            job_app.state.job_files,
            read_surya=recognize,
            review_dtbook_figure=OllamaPageReviewer("qwen").review_dtbook_figure,
            adapt_pdf_text=OllamaInstructionAdapter("qwen", propose),
        )
        job = client.get(url).json()
        assert job["status"] == "succeeded", job
        assert (
            calls.count("surya")
            == calls.count("vision")
            == (2 if grouped else int(not described))
        )
        assert calls.count("texte") == int(simplify)
        assert any("Support visuel" in alert for alert in job["review_alerts"]) is (
            not described
        )
        assert any("reformulation" in alert for alert in job["review_alerts"]) is (
            proposal == "Entoure 13 cm."
        )
        output = Document(BytesIO(client.get(url + "/result").content))
        paragraphs = [p.text for p in output.paragraphs]
        assert expected in paragraphs
        assert "Tu dois entourer 15 cm." in paragraphs
        assert "Page source 12" in paragraphs
        assert output.tables[0].cell(1, 0).text == "12 cm"
        assert len(output.inline_shapes) == (2 if grouped else 1)
        if described:
            assert (
                output.inline_shapes[0]._inline.docPr.get("descr") == "Un trait gradué"
            )
            assert "Figure A" in paragraphs
        assert client.get(url + "/result?format=pdf&final=true").status_code == 409
        assert client.post(url + "/validate-pdf").status_code == 200
        assert client.get(url + "/result?format=pdf&final=true").status_code == 200


def test_dtbook_missing_image_is_reported_in_the_job(job_app, profile_settings):
    with TestClient(job_app) as client:
        profile = client.post("/profiles", json=profile_settings).json()
        upload = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile["id"]},
            files={
                "document": ("livre.zip", _dtbook_exercise_zip(include_image=False))
            },
        )
        assert upload.status_code == 202
        url = upload.headers["Location"]
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        job = client.get(url).json()
        assert job["status"] == "failed"
        assert "L’image « cercle.png » manque" in job["error"]
        assert not job["final_pdf_available"]
        assert client.get(url + "/result").status_code == 409


def test_review_settings_keep_edits_and_last_final_pdf(
    job_app, profile_settings, monkeypatch
):
    def render(path, font, **_settings):
        doc = Document(path)
        content = " ".join(p.text for p in doc.paragraphs)
        path.with_suffix(".pdf").write_bytes(
            build_pdf(f"BT /F1 14 Tf 50 350 Td ({content}) Tj ET".encode())
        )
        return [content], ""

    monkeypatch.setattr("src.adapters.review.document.render_document", render)
    with TestClient(job_app) as client:
        profile = client.post("/profiles", json=profile_settings).json()
        pdf = build_pdf(b"BT /F1 14 Tf 50 350 Td (Alpha) Tj ET")
        upload = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile["id"]},
            files={"document": ("alpha.pdf", pdf)},
        )
        url = upload.headers["Location"]
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        first = client.get(url + "/review/1").json()
        assert first["settings"]["font_size"] == profile_settings["font_size"]
        approved = client.put(
            url + "/review/1",
            json={
                "revision": first["revision"],
                "validate": True,
                "edits": {"0": "Beta"},
            },
        ).json()
        final = url + "/result?format=pdf&final=true"
        sealed = client.get(final).content
        changed = client.put(
            url + "/review/1",
            json={
                "revision": approved["revision"],
                "validate": False,
                "edits": {},
                "settings": {"font_size": 30, "transcriber_note": "Une note."},
            },
        )
        assert changed.status_code == 200, changed.text
        view = changed.json()
        assert (
            view["settings"]["font_size"] == 30
            and view["transcriber_note"] == "Une note."
        )
        assert view["validated"] == [] and view["blocks"][0]["text"] == "Beta"
        result = Document(BytesIO(client.get(url + "/result").content))
        assert result.paragraphs[-1].runs[0].font.size.pt == 30
        assert client.get(final).content == sealed
        assert (
            client.get("/profiles/" + profile["id"]).json()["font_size"]
            == profile_settings["font_size"]
        )
        assert (
            client.put(
                url + "/review/1",
                json={
                    "revision": approved["revision"],
                    "validate": False,
                    "edits": {},
                    "settings": {"font_size": 26},
                },
            ).status_code
            == 409
        )
        monkeypatch.setattr(
            "src.adapters.review.document.render_document",
            lambda *_args, **_kwargs: ([], ""),
        )
        before_failure = client.get(url + "/result").content
        failed = client.put(
            url + "/review/1",
            json={
                "revision": view["revision"],
                "validate": False,
                "edits": {},
                "settings": {"font_size": 26},
            },
        )
        assert failed.status_code == 422
        assert client.get(url + "/review/1").json()["revision"] == view["revision"]
        assert client.get(url + "/result").content == before_failure
        assert client.get(final).content == sealed
