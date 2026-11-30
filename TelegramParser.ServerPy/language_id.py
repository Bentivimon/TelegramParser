"""Z3-LID-NORMALIZATION (LID half)

Automatic language identification for `Comments.CommentText`.

Deliberately NOT a statistical/ML model (no fastText/langdetect/CLD3
dependency): this project is offline-first (checklist Z1) and the two
languages that actually matter here are Ukrainian and Russian (see
`SenderCrossCountryStatistics.UaCommentsCount` / `RuCommentsCount` -
that UA/RU split already exists in the schema; this module is what can
make per-COMMENT language attribution, rather than only per-sender
country, possible). A rule-based detector needs no model file, no
network access to fetch one, and is fully deterministic and unit
testable with no dependency at all - consistent with raw_storage.py's
and audit_log.py's "pure function, no external state" design.

How it works: a weighted combination of (a) Cyrillic letters that exist
in exactly one of Ukrainian/Russian ("і"/"ї"/"є"/"ґ" only exist in
Ukrainian; "ы"/"э"/"ъ"/"ё" only exist in Russian - modern orthography),
and (b) a small built-in stopword list per language, to catch short
texts that happen to use no exclusive letter (e.g. "привіт"/"привет").
Latin-script text is classified "en" when it also matches common
English function words, otherwise "other" (a Latin-script language this
heuristic was not built for, e.g. Polish).

Honesty note (do not overclaim): this has NOT been measured against a
reference labelled corpus - "П3. LID >=95%" accuracy (checklist §2.3)
is a specific, separate deliverable (a labelled test set + confusion
matrix, see docs/requirements.md and STAGE_1_RESULTS.md) that has not
been produced yet. tests/test_lid.py checks that this heuristic behaves
sensibly on clear-cut examples, which is a much weaker claim than a
certified accuracy figure. If a measured accuracy run against a real
corpus falls short of 95%, the fix is to replace the body of
detect_language() with a trained classifier (e.g. fastText's lid.176,
once network/model-file provisioning for it is solved) - callers should
depend only on this function's signature, not on it being a heuristic.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# Letters that exist in exactly one of standard Ukrainian / Russian orthography.
_UK_ONLY_LETTERS = set("іїєґІЇЄҐ")
_RU_ONLY_LETTERS = set("ыэъёЫЭЪЁ")

_CYRILLIC_RE = re.compile(r"[Ѐ-ӿ]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_WORD_RE = re.compile(r"[\w'’-]+", re.UNICODE)

# Small, deliberately short stopword lists - common short function/greeting
# words that are distinctive of one language, to help on texts with no
# exclusive letter at all (e.g. "привіт" vs "привет").
_UK_STOPWORDS = {
    "це", "та", "або", "який", "яка", "яке", "дуже", "немає", "дякую",
    "був", "була", "вже", "треба", "також", "його", "її", "вони", "цей",
    "щоб", "коли", "усі", "привіт", "будь", "ласка", "добре", "можна",
    "спасибі", "дякуємо",
}
_RU_STOPWORDS = {
    "это", "или", "который", "очень", "нет", "спасибо", "был", "была",
    "уже", "нужно", "также", "его", "её", "они", "этот", "чтобы", "когда",
    "все", "привет", "пожалуйста", "хорошо", "можно", "спасибо",
}
_EN_STOPWORDS = {
    "the", "and", "is", "are", "this", "that", "you", "for", "with",
    "have", "was", "were", "not", "but", "what", "how", "why", "thanks",
    "hello", "please",
}

GENESIS_CODE = "unknown"  # returned when there is no text / no signal at all


@dataclass
class LanguageResult:
    code: str          # "uk" | "ru" | "en" | "other" | "unknown"
    confidence: float   # 0.0-1.0, a margin-based heuristic confidence, not a probability
    method: str         # identifies which detector produced this, for future swap-out


def _tokenize_lower(text: str) -> list[str]:
    return [w.lower() for w in _WORD_RE.findall(text)]


def _score(code_hits: int, marker_hits: int) -> float:
    # Markers (exclusive letters) are a stronger signal than stopword hits,
    # so they are weighted higher.
    return marker_hits * 3.0 + code_hits * 2.0


def detect_language(text: str | None) -> LanguageResult:
    """Pure function: no I/O, no shared state - safe to call per-comment
    and to unit test directly (see tests/test_lid.py)."""
    if not text:
        return LanguageResult(GENESIS_CODE, 1.0, "heuristic-v1")

    normalized = unicodedata.normalize("NFC", text)
    words = set(_tokenize_lower(normalized))
    if not words and not _CYRILLIC_RE.search(normalized) and not _LATIN_RE.search(normalized):
        return LanguageResult(GENESIS_CODE, 1.0, "heuristic-v1")

    cyrillic_count = len(_CYRILLIC_RE.findall(normalized))
    latin_count = len(_LATIN_RE.findall(normalized))

    if cyrillic_count == 0 and latin_count > 0:
        en_hits = len(words & _EN_STOPWORDS)
        if en_hits > 0:
            confidence = min(1.0, 0.5 + 0.1 * en_hits)
            return LanguageResult("en", confidence, "heuristic-v1")
        # Latin-script text with no recognised English function word: could
        # be English anyway (short texts, proper nouns, emoji-only, etc.) or
        # another Latin-script language - genuinely ambiguous, low confidence.
        return LanguageResult("other", 0.3, "heuristic-v1")

    if cyrillic_count == 0:
        return LanguageResult(GENESIS_CODE, 0.0, "heuristic-v1")

    uk_markers = sum(1 for ch in normalized if ch in _UK_ONLY_LETTERS)
    ru_markers = sum(1 for ch in normalized if ch in _RU_ONLY_LETTERS)
    uk_hits = len(words & _UK_STOPWORDS)
    ru_hits = len(words & _RU_STOPWORDS)

    score_uk = _score(uk_hits, uk_markers)
    score_ru = _score(ru_hits, ru_markers)

    if score_uk == 0.0 and score_ru == 0.0:
        # Cyrillic text using only vocabulary shared between the two
        # languages, and no recognised stopword either - cannot
        # distinguish uk/ru with this method. Documented limitation, not
        # a silent wrong guess.
        return LanguageResult("other", 0.2, "heuristic-v1")

    if score_uk >= score_ru:
        winner, loser = "uk", score_ru
        top = score_uk
    else:
        winner, loser = "ru", score_uk
        top = score_ru

    confidence = top / (top + loser) if (top + loser) > 0 else 0.5
    return LanguageResult(winner, round(confidence, 3), "heuristic-v1")
