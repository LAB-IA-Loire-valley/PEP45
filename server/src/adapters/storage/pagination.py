"""Opaque keyset cursors scoped to a search query."""

import json
from base64 import urlsafe_b64decode, urlsafe_b64encode
from math import isfinite
from uuid import UUID


def encode_cursor(query, key, identifier):
    return (
        urlsafe_b64encode(json.dumps([query, key, str(identifier)]).encode())
        .decode()
        .rstrip("=")
    )


def decode_cursor(value, query, numeric=False):
    if value is None:
        return None
    try:
        q, key, identifier = json.loads(
            urlsafe_b64decode(value + "=" * (-len(value) % 4))
        )
        if q != query or (
            type(key) not in (int, float) if numeric else not isinstance(key, str)
        ):
            raise ValueError
        if not isinstance(identifier, str) or (numeric and not isfinite(key)):
            raise ValueError
        return key, UUID(identifier)
    except (ValueError, TypeError, UnicodeError) as exc:
        raise ValueError("Curseur de recherche invalide.") from exc


def pattern(query):
    return (
        "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    )
