"""Z3 TF-IDF/NMF persistence (checklist Z3's combined "keywords/topics"
line - see TelegramParser.ChannelAudience/analytics_topics.py's module
docstring and sql/migrations/0005_topics.sql).

write_topic_assignments() needs a real engine/database for its actual
INSERT/UPDATE path (an in-memory SQLite engine works for a quick local
check, but this repo's convention - see test_audit_anchor.py and
test_recovery.py - is to leave anything that needs a live DB/container to
the manual end-to-end verification pass rather than this pytest suite).
This file instead locks down its two guard clauses, which return before
touching the engine at all - passing an engine stub whose .begin() raises
proves a regression that fell through a guard would be caught loudly
(an AssertionError) rather than this test just quietly matching 0 either way.
"""
import pandas as pd

import analytics_topics


class _ExplodingEngine:
    """engine.begin() raises - if either guard clause below regresses and
    falls through to the real DB-access path, this turns that into a loud
    failure instead of a coincidental, silently-swallowed 0."""

    def begin(self):
        raise AssertionError("write_topic_assignments reached the engine - "
                              "a guard clause that should have short-circuited did not")


def test_missing_id_column_is_skipped_without_touching_engine():
    df = pd.DataFrame({"ChannelUserName": ["chanA", "chanB"]})
    n = analytics_topics.write_topic_assignments(
        _ExplodingEngine(), df, topic_labels=[0, 1], topic_keywords=["a", "b"],
        analysis_run_id="run-1", created_utc_iso="2026-11-30T00:00:00+00:00",
    )
    assert n == 0


def test_length_mismatch_is_skipped_without_touching_engine():
    df = pd.DataFrame({"Id": [1, 2, 3], "ChannelUserName": ["chanA", "chanA", "chanB"]})
    n = analytics_topics.write_topic_assignments(
        _ExplodingEngine(), df, topic_labels=[0, 1], topic_keywords=["a", "b"],  # only 2 labels for 3 rows
        analysis_run_id="run-1", created_utc_iso="2026-11-30T00:00:00+00:00",
    )
    assert n == 0
