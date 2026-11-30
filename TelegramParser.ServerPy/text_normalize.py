"""Z3-LID-NORMALIZATION (normalisation half)

Text cleanup for `Comments.CommentText` -> `Comments.NormalizedText`.
Pure function, no external state - unit testable directly (see
tests/test_normalization.py), same design philosophy as language_id.py.

What this does: Unicode NFC normalisation (so visually-identical text
that differs only in codepoint composition compares equal), replacement
of non-breaking/zero-width/exotic whitespace with plain spaces, removal
of zero-width formatting characters, and collapsing any run of
whitespace (including newlines - CommentText already has literal
newlines replaced with spaces upstream in
telegram_management_service.py, but this is defensive for any other
caller) down to a single space, then trimming.

What this deliberately does NOT do (documented, not silently skipped):
- No spelling/typo correction, no stemming/lemmatisation.
- No emoji/markup stripping - emoji are left as-is (they may be
  meaningful signal, e.g. for sentiment, out of scope here).
- No PII redaction.
"П3. Normalisation >=98%" (checklist §2.3) needs a reference
input/expected-output pair set to measure against - not produced yet
(see STAGE_1_RESULTS.md); this module is the mechanism that would be
measured, not a claim that the target is already met.
"""
from __future__ import annotations

import re
import unicodedata

# NBSP (\xa0), narrow NBSP, various Unicode space separators.
_WHITESPACE_RE = re.compile(r"[\s   -     　]+")
# Zero-width space/non-joiner/joiner, BOM/zero-width no-break space.
_ZERO_WIDTH_RE = re.compile(r"[​‌‍﻿]")


def normalize_text(text: str | None) -> str:
    if not text:
        return ""
    normalized = unicodedata.normalize("NFC", text)
    normalized = _ZERO_WIDTH_RE.sub("", normalized)
    normalized = _WHITESPACE_RE.sub(" ", normalized)
    return normalized.strip()


def is_empty(normalized_text: str) -> bool:
    """A normalized text that is empty means the original comment carried
    no text content (media-only: sticker/photo/voice/etc. with no
    caption). This is a coarse text/non-text split, NOT the full message
    "typing" (content-type) classification the checklist also asks for
    (photo vs video vs voice vs sticker, ...) - that would need the raw
    Telegram message's media type captured at ingestion, which is a
    separate, not-yet-implemented change (see docs/metadata_registry.md)."""
    return normalized_text == ""
