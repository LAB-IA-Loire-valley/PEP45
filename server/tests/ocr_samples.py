from io import BytesIO

from pdf_samples import build_pdf
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter


def build_scan(
    *, hybrid: bool = False, page_count: int = 1, blank_page: int | None = None
) -> bytes:
    image = Image.new("RGB", (840, 1000), "white")
    font = ImageFont.truetype("DejaVuSans.ttf", 46)
    draw = ImageDraw.Draw(image)
    draw.text((96, 330), "Complète la phrase.", font=font, fill="black")
    draw.text((96, 410), "Le chat dort.", font=font, fill="black")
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
