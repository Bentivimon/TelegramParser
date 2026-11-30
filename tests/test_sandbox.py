"""TZ-Sandbox

Real tests (not a skip-stub) for sandbox/synthetic_data/generate.py - the
fabricated-data generator the demo (sandbox/demo_pipeline/run_demo.py) and
tutorial (sandbox/tutorials/) run against. Determinism matters here: the
same seed must always produce the same dataset, or the demo/tutorial stop
being reproducible.

This does NOT test run_demo.py itself (an orchestration script, not a
library) - it was run directly by hand against this repo's real
raw_storage.py/language_id.py/text_normalize.py/export_catalog.py (30 and
10 synthetic rows, both completed all 5 steps with every verification
reporting OK) - see sandbox/demo_pipeline/README.md.
"""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "sandbox", "synthetic_data"))

from generate import generate_synthetic_comment_dicts, FAKE_CHANNELS


def test_same_seed_is_deterministic():
    a = generate_synthetic_comment_dicts(25, seed=7)
    b = generate_synthetic_comment_dicts(25, seed=7)
    assert a == b


def test_different_seed_usually_differs():
    a = generate_synthetic_comment_dicts(25, seed=1)
    b = generate_synthetic_comment_dicts(25, seed=2)
    assert a != b


def test_row_count_matches_request():
    rows = generate_synthetic_comment_dicts(17)
    assert len(rows) == 17


def test_comment_ids_are_unique_and_sequential():
    rows = generate_synthetic_comment_dicts(50)
    ids = [r["CommentId"] for r in rows]
    assert ids == list(range(1, 51))


def test_only_fake_channels_are_used():
    rows = generate_synthetic_comment_dicts(50)
    for r in rows:
        assert r["ChannelUserName"] in FAKE_CHANNELS


def test_country_is_uk_or_ru():
    rows = generate_synthetic_comment_dicts(50)
    for r in rows:
        assert r["Country"] in ("UK", "RU")


def test_expected_language_is_one_of_known_codes():
    rows = generate_synthetic_comment_dicts(50)
    for r in rows:
        assert r["expected_language"] in ("uk", "ru", "en", "unknown")
