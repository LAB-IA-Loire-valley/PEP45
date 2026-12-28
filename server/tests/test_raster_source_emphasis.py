from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

from src.adapters.pdf.pdf_raster_emphasis import add_raster_emphasis
from src.domain.ocr import OcrPage, OcrWord, SourceBox


def test_reads_clear_bold_and_underlined_words_from_a_scan():
    image = Image.new("L", (860, 110), "white")
    draw = ImageDraw.Draw(image)
    regular = ImageFont.truetype("DejaVuSans.ttf", 46)
    bold = ImageFont.truetype("DejaVuSans-Bold.ttf", 46)
    tokens = []
    x = 20
    for word in ("porte", "petite", "tasse", "pomme", "verre"):
        font = bold if word == "tasse" else regular
        bbox = draw.textbbox((x, 20), word, font=font)
        draw.text((x, 20), word, fill=0, font=font)
        tokens.append(OcrWord(word, False, SourceBox(*bbox)))
        x = bbox[2] + 24
        if word == "verre":
            draw.line((bbox[0], bbox[3] + 5, bbox[2] - 1, bbox[3] + 5), fill=0, width=2)
    data = BytesIO()
    image.save(data, format="PNG")
    page = add_raster_emphasis(OcrPage(1, (tuple(tokens),)), data.getvalue())
    assert [w.text for w in page.lines[0] if w.source_bold] == ["tasse"]
    assert [w.text for w in page.lines[0] if w.source_underline] == ["verre"]
    assert all(w.source_bold is not None for w in page.lines[0])


def test_leaves_the_weight_unknown_when_letters_have_no_clear_contrast():
    image = Image.new("L", (860, 110), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("DejaVuSans.ttf", 46)
    tokens = []
    for x, word in zip((20, 200, 400), ("porte", "petite", "tasse"), strict=True):
        bbox = draw.textbbox((x, 20), word, font=font)
        draw.text((x, 20), word, fill=0, font=font)
        tokens.append(OcrWord(word, False, SourceBox(*bbox)))
    data = BytesIO()
    image.save(data, format="PNG")
    page = add_raster_emphasis(OcrPage(1, (tuple(tokens),)), data.getvalue())
    assert all(w.source_bold is None for w in page.lines[0])
