from io import BytesIO

from ocr_samples import build_illustrated_page, build_scan
from PIL import Image

from src.adapters.ocr import open_pdf_ocr, parse_tesseract_tsv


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
    box = lines[0][0].box
    assert box is not None
    assert (box.left, box.top, box.right, box.bottom) == (20, 20, 30, 30)


def test_real_ocr_recognises_printed_french_from_a_raster_pdf(tesseract_available):
    with open_pdf_ocr(build_scan()) as recognize:
        page = recognize(1)
    text = "\n".join(" ".join(w.text for w in line) for line in page.lines)
    assert "Complète la phrase." in text
    assert "Le chat dort." in text
    assert not page.figures


def test_ocr_preserves_the_original_region_of_an_isolated_figure(tesseract_available):
    with open_pdf_ocr(build_illustrated_page()) as recognize:
        page = recognize(1)
    (figure,) = page.figures
    assert figure.box.top > page.lines[0][0].box.bottom
    assert figure.box.bottom < page.lines[-1][0].box.top
    with Image.open(BytesIO(figure.png)) as image:
        red, green, blue = image.convert("RGB").getpixel(
            (image.width // 2, image.height // 2)
        )
        assert blue > 200 and red < 30 and green < 30
