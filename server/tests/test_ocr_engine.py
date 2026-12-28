from io import BytesIO

from ocr_samples import build_illustrated_page, build_scan
from pdf_samples import build_pdf
from PIL import Image

from src.adapters.pdf.ocr import open_pdf_ocr, parse_tesseract_tsv
from src.domain.ocr import OcrParagraph, SourceFigure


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


def test_native_title_and_colored_vector_figure_coexist(tesseract_available):
    source = build_pdf(
        b"BT /F1 17 Tf 26 367 Td (12) Tj ET\n"
        b"BT /F1 27 Tf 60 364 Td (Parcours) Tj ET\n"
        b"BT /F1 24 Tf 170 364 Td (balises) Tj ET\n"
        b"BT /F1 15 Tf 38 290 Td (Suis le chemin.) Tj ET\n"
        b"0.80 0.93 0.75 rg 0 157 400 116 re f\n"
        b"0 0 0 RG 2 w 111 191 m 139 258 214 169 274 230 c S\n"
        b"0 0 0 rg BT /F1 12 Tf 170 235 Td (9 cm) Tj ET\n"
        b"BT /F1 15 Tf 38 126 Td (Ecris la distance.) Tj ET\n"
    )
    layouts = []

    def review_layout(image, page):
        layouts.append(page.paragraphs)
        return page

    with open_pdf_ocr(source, review_layout=review_layout) as recognize:
        page = recognize(1)

    assert layouts == [page.paragraphs]
    assert page.printed_number == "12"
    assert page.paragraphs is not None
    title, instruction, figure, question = page.paragraphs
    assert isinstance(title, OcrParagraph) and title.role == "title"
    assert [word.text for word in title.words] == ["Parcours balises"]
    assert isinstance(instruction, OcrParagraph)
    assert "chemin" in " ".join(word.text for word in instruction.words)
    assert isinstance(figure, SourceFigure)
    assert isinstance(question, OcrParagraph)
    assert "distance" in " ".join(word.text for word in question.words)


def test_dotted_response_lines_keep_the_word_fragments_on_both_sides(
    tesseract_available,
):
    source = build_pdf(
        b"BT /F1 15 Tf 38 290 Td (Complete chaque mot.) Tj ET\n"
        b"BT /F1 19 Tf 38 245 Td (ca) Tj ET\n"
        b"BT /F1 19 Tf 104 245 Td (n) Tj ET\n"
        b"BT /F1 19 Tf 168 245 Td (ch) Tj ET\n"
        b"BT /F1 19 Tf 239 245 Td (t) Tj ET\n"
        b"[1 2] 0 d 0.6 w 58 245 m 101 245 l S 190 245 m 236 245 l S\n"
    )
    with open_pdf_ocr(source) as recognize:
        page = recognize(1)

    (drawing,) = page.figures
    assert drawing.box.left < 38 * 300 / 72
    assert drawing.box.right > 240 * 300 / 72
    assert drawing.box.top > 125 * 300 / 72
    assert any("Complete" in word.text for word in page.lines[0])
