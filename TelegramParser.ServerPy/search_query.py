"""Z3-D31-SEARCH

Small, pure helpers around the free-text part of comment search. The
actual matching/ranking (websearch_to_tsquery / ts_rank against
Comments.SearchVector - see sql/migrations/0004_search_index.sql) has to
run in Postgres and is not something this module does; what belongs here
is the part that doesn't need a database and can be unit tested directly
(see tests/test_search.py).
"""
from __future__ import annotations

import re

MAX_QUERY_LENGTH = 300

_WHITESPACE_RE = re.compile(r"\s+")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def sanitize_query(raw_query: str | None) -> str:
    """Trim, collapse whitespace, strip control characters, and cap length
    on a free-text search query before it reaches websearch_to_tsquery().

    websearch_to_tsquery() itself is passed as a bound parameter (never
    string-concatenated into SQL), so this is not an injection defence -
    Postgres already treats the raw text safely. This exists for (a)
    cheap abuse prevention (very long queries), and (b) not sending
    control characters or excess whitespace into search/audit logs.
    """
    if not raw_query:
        return ""
    cleaned = _CONTROL_CHARS_RE.sub("", raw_query)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    return cleaned[:MAX_QUERY_LENGTH]


def is_empty_query(sanitized_query: str) -> bool:
    return sanitized_query == ""
