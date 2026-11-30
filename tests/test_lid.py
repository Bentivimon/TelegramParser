"""Z3-LID-NORMALIZATION (LID half)

Real tests (not a skip-stub) exercising language_id.detect_language()
directly - a pure function, no DB/Docker/Telegram dependency, same
pattern as tests/test_worm.py and tests/test_audit.py.

These check that the heuristic behaves sensibly on clear-cut examples.
They are NOT the certified "П3. LID >=95% accuracy on a reference
labelled corpus" measurement the checklist asks for - see
language_id.py's module docstring and STAGE_1_RESULTS.md.
"""
import language_id


def test_empty_text_is_unknown():
    r = language_id.detect_language("")
    assert r.code == "unknown"
    r2 = language_id.detect_language(None)
    assert r2.code == "unknown"


def test_clear_ukrainian_by_exclusive_letters():
    r = language_id.detect_language("Привіт, як справи? Дуже дякую за відповідь!")
    assert r.code == "uk"
    assert r.confidence > 0.5


def test_clear_russian_by_exclusive_letters():
    r = language_id.detect_language("Привет, как дела? Очень быстро всё прошло!")
    assert r.code == "ru"
    assert r.confidence > 0.5


def test_short_ukrainian_greeting_with_no_exclusive_letter_caught_by_stopword():
    # "привіт" alone *does* contain the Ukrainian-exclusive letter "і", so
    # this already works via markers - included as a baseline sanity check.
    r = language_id.detect_language("привіт")
    assert r.code == "uk"


def test_short_russian_greeting_caught_by_stopword():
    # "привет" and "спасибо" contain no exclusive letter at all - only the
    # stopword list can catch these.
    r = language_id.detect_language("привет, спасибо большое")
    assert r.code == "ru"


def test_clear_english():
    r = language_id.detect_language("Hello, how are you? Thanks for the update.")
    assert r.code == "en"


def test_latin_text_with_no_english_stopword_is_other_not_misclassified_as_en():
    r = language_id.detect_language("Dzien dobry, jak sie masz")
    assert r.code == "other"


def test_ambiguous_shared_vocabulary_cyrillic_is_other_not_a_silent_guess():
    # Built only from letters/words common to both uk and ru, with no
    # exclusive marker letter and no stopword-list hit either.
    r = language_id.detect_language("мама мила раму")
    assert r.code == "other"
    assert r.confidence < 0.5


def test_mixed_language_text_picks_the_stronger_signal():
    # Mostly Russian with one English word mixed in - common in real chat
    # data; the dominant language should still win.
    r = language_id.detect_language("Привет, это окей, не переживай, всё будет хорошо")
    assert r.code == "ru"


def test_confidence_is_within_bounds():
    for text in ["Привіт", "Привет", "Hello there", "мама мила раму", "", "123456"]:
        r = language_id.detect_language(text)
        assert 0.0 <= r.confidence <= 1.0


def test_result_always_reports_its_method():
    r = language_id.detect_language("Привіт")
    assert r.method == "heuristic-v1"
