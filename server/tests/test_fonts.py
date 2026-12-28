def test_font_resolution_distinguishes_the_requested_family_from_a_substitute():
    from src.adapters.reading.fonts import resolve_font

    font = resolve_font("PEP45 Missing Font Family", bold=True)
    if font is None:
        return
    assert font.requested == "PEP45 Missing Font Family"
    assert font.family and font.style and font.path
    assert not font.exact
