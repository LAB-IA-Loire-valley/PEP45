from io import BytesIO

from pdf_samples import build_pdf
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter, Transformation


def build_scan(
    *,
    hybrid: bool = False,
    page_count: int = 1,
    blank_page: int | None = None,
    illustrated: bool = False,
) -> bytes:
    image = Image.new("RGB", (840, 1000), "white")
    font = ImageFont.truetype("DejaVuSans.ttf", 46)
    draw = ImageDraw.Draw(image)
    draw.text((96, 330), "Complète la phrase.", font=font, fill="black")
    draw.text((96, 410), "Le chat dort.", font=font, fill="black")
    if illustrated:
        draw.rectangle((255, 585, 585, 765), fill=(15, 95, 190))
    scanned = BytesIO()
    image.save(scanned, format="PDF", resolution=144.0)
    if not hybrid and page_count == 1 and blank_page is None:
        return scanned.getvalue()

    writer = PdfWriter()
    for number in range(1, page_count + 1):
        if number == blank_page:
            writer.add_blank_page(width=420, height=500)
        else:
            scanned.seek(0)
            writer.append(scanned)
    if hybrid:
        heading = build_pdf(b"BT /F1 14 Tf 50 380 Td (Exercice de lecture) Tj ET")
        writer.pages[0].merge_page(PdfReader(BytesIO(heading)).pages[0])
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def build_illustrated_page() -> bytes:
    source = build_pdf(
        b"BT /F1 22 Tf 45 348 Td (Observe le dessin.) Tj ET "
        b"BT /F1 22 Tf 45 110 Td (Combien de sommets ?) Tj ET"
    )
    with Image.new("RGB", (240, 150), "white") as figure:
        draw = ImageDraw.Draw(figure)
        draw.polygon(((30, 115), (120, 25), (210, 115)), fill="blue")
        rendered = BytesIO()
        figure.save(rendered, format="PDF", resolution=72.0)
    writer = PdfWriter(clone_from=BytesIO(source))
    writer.pages[0].merge_transformed_page(
        PdfReader(rendered).pages[0], Transformation().scale(0.7).translate(45, 205)
    )
    output = BytesIO()
    writer.write(output)
    return output.getvalue()
