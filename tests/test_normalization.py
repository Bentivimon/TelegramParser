"""Z3-LID-NORMALIZATION (normalisation half)

Real tests (not a skip-stub) exercising text_normalize.normalize_text()
directly - pure function, no DB/Docker dependency.
"""
import unicodedata

import text_normalize


def test_none_and_empty_become_empty_string():
    assert text_normalize.normalize_text(None) == ""
    assert text_normalize.normalize_text("") == ""


def test_plain_text_is_unchanged():
    assert text_normalize.normalize_text("hello world") == "hello world"


def test_collapses_internal_whitespace_runs():
    assert text_normalize.normalize_text("hello    world\t\tagain") == "hello world again"


def test_strips_leading_and_trailing_whitespace():
    assert text_normalize.normalize_text("   hello world   ") == "hello world"


def test_newlines_collapse_to_single_space():
    assert text_normalize.normalize_text("line one\nline two\r\nline three") == "line one line two line three"


def test_nbsp_and_exotic_spaces_become_plain_space():
    text = "hello world again　now"
    assert text_normalize.normalize_text(text) == "hello world again now"


def test_zero_width_characters_are_removed():
    text = "hel​lo‌world﻿"
    assert text_normalize.normalize_text(text) == "helloworld"


def test_nfc_normalization_makes_equivalent_forms_equal():
    # "й" as a single precomposed codepoint vs "и" + combining breve (U+0306)
    composed = "й"
    decomposed = "и" + "̆"
    assert composed != decomposed  # different byte sequences before normalizing
    assert text_normalize.normalize_text(composed) == text_normalize.normalize_text(decomposed)
    assert unicodedata.normalize("NFC", decomposed) == composed


def test_is_empty_true_for_media_only_comment():
    assert text_normalize.is_empty(text_normalize.normalize_text("")) is True
    assert text_normalize.is_empty(text_normalize.normalize_text("   ​  ")) is True


def test_is_empty_false_for_real_text():
    assert text_normalize.is_empty(text_normalize.normalize_text("hi")) is False


def test_idempotent_on_already_normalized_text():
    once = text_normalize.normalize_text("hello   world\n\nagain")
    twice = text_normalize.normalize_text(once)
    assert once == twice
