import re

REFERENCE = re.compile(
    r"\b(?P<item>mots?|lettres?|phrases?|verbes?|nombres?|syllabes?|éléments?|"
    r"noms?|adjectifs?|passages?|extraits?) +"
    r"(?P<format>(?:(?:écrit[e]?s?|imprimé[e]?s?) +)?"
    r"(?:(?P<bold>en +gras)|souligné[e]?s?))\b",
    re.IGNORECASE,
)
REFERENCE_SPACES = str.maketrans("\u00a0\u202f", "  ")


def has_source_reference(text: str) -> bool:
    return bool(REFERENCE.search(text.translate(REFERENCE_SPACES)))
