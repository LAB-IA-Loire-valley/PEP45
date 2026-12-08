import os
import shutil
import subprocess

import pytest
from ocr_samples import build_scan

from src.adapters.ocr import parse_tesseract_tsv, recognize_pdf_page


@pytest.fixture(scope="session")
def tesseract_available():
    command = os.environ.get("PEP45_TESSERACT_BIN", "tesseract")
    if shutil.which(command):
        languages = (
            subprocess.run(
                [command, "--list-langs"],
                capture_output=True,
                check=True,
                timeout=10,
            )
            .stdout.decode("utf-8")
            .splitlines()
        )
        if "fra" in languages:
            return
    if os.environ.get("PEP45_REQUIRE_OCR_TESTS") == "1":
        pytest.fail("La CI exige Tesseract et les données de langue fra.")
    pytest.skip("Tesseract et la langue française sont nécessaires pour ce test.")


def test_tsv_preserves_lines_and_marks_low_confidence_words():
    tsv = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop"
        "\twidth\theight\tconf\ttext\n"
        "5\t1\t1\t1\t1\t1\t20\t20\t10\t10\t98.0\tUn\n"
        "5\t1\t1\t1\t1\t2\t30\t20\t10\t10\t45.0\tmot\n"
        "5\t1\t1\t1\t2\t1\t20\t40\t10\t10\t89.0\tSecond\n"
    )
    lines = parse_tesseract_tsv(tsv).lines
    assert [[w.text for w in line] for line in lines] == [["Un", "mot"], ["Second"]]
    assert [[w.uncertain for w in line] for line in lines] == [[False, True], [False]]


def test_real_ocr_recognises_printed_french_from_a_raster_pdf(tesseract_available):
    page = recognize_pdf_page(build_scan(), 1)
    text = "\n".join(" ".join(w.text for w in line) for line in page.lines)
    assert "Complète la phrase." in text
    assert "Le chat dort." in text
