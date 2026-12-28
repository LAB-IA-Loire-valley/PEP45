"""Draw syllable arcs at the positions reported by the paginated text renderer."""

from pathlib import Path

from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, NameObject

from src.adapters.word.word_arcs import ARC_LINK


def _arc_path(rect, color):
    left, bottom, right, _ = map(float, rect)
    width = right - left
    if width < 3:
        return ""
    inset = min(1.0, width * 0.1)
    left += inset
    right -= inset
    y = bottom - 0.75
    depth = min(5.5, max(2.5, width * 0.2))
    red, green, blue = (component / 255 for component in bytes.fromhex(color))
    return (
        f"{red:.4f} {green:.4f} {blue:.4f} RG\n"
        f"{left:.3f} {y:.3f} m "
        f"{left + width * 0.2:.3f} {y - depth:.3f} "
        f"{right - width * 0.2:.3f} {y - depth:.3f} "
        f"{right:.3f} {y:.3f} c S\n"
    )


def draw_reading_arcs(
    source: Path, target: Path, markers: dict[str, str]
) -> tuple[int, int]:
    """Consume temporary marker rectangles and retain the original text and links."""
    writer = PdfWriter(clone_from=source)
    drawn = 0
    positioned = set()
    for page in writer.pages:
        references = page.get("/Annots", [])
        if not references:
            continue
        remaining = ArrayObject()
        arcs = []
        for ref in references:
            annotation = ref.get_object()
            action = annotation.get("/A")
            uri = str(action.get("/URI", "")) if action else ""
            if not uri.startswith(ARC_LINK) or uri not in markers:
                remaining.append(ref)
                continue
            arc = _arc_path(annotation["/Rect"], markers[uri])
            if arc:
                arcs.append(arc)
                positioned.add(uri)
        if len(remaining) != len(references):
            if remaining:
                page[NameObject("/Annots")] = remaining
            else:
                del page["/Annots"]
        if arcs:
            contents = page.get_contents()
            stream = DecodedStreamObject()
            stream.set_data(
                (contents.get_data() if contents is not None else b"")
                + ("\nq\n0.85 w 1 J\n" + "".join(arcs) + "Q\n").encode("ascii")
            )
            page.replace_contents(stream.flate_encode())
            drawn += len(arcs)
    writer.compress_identical_objects(remove_duplicates=False, remove_unreferenced=True)
    writer.write(target)
    return drawn, len(positioned)
