"""Tests for the topic assignments file consumed by management-app."""
import json

import pandas as pd

import analytics_topics


def test_missing_id_column_skips_writing_assignments(tmp_path):
    df = pd.DataFrame({"ChannelUserName": ["chanA", "chanB"]})
    count = analytics_topics.write_topic_assignments_file(
        str(tmp_path), df, topic_labels=[0, 1], topic_keywords=["a", "b"],
        analysis_run_id="run-1", created_utc_iso="2026-11-30T00:00:00+00:00",
    )
    assert count == 0
    assert list(tmp_path.iterdir()) == []


def test_length_mismatch_skips_writing_assignments(tmp_path):
    df = pd.DataFrame({"Id": [1, 2, 3], "ChannelUserName": ["chanA", "chanA", "chanB"]})
    count = analytics_topics.write_topic_assignments_file(
        str(tmp_path), df, topic_labels=[0, 1], topic_keywords=["a", "b"],
        analysis_run_id="run-1", created_utc_iso="2026-11-30T00:00:00+00:00",
    )
    assert count == 0
    assert list(tmp_path.iterdir()) == []


def test_writes_channel_scoped_topics_and_comment_assignments(tmp_path):
    df = pd.DataFrame({"Id": [11, 12, 13], "ChannelUserName": ["chanA", "chanB", "chanA"]})
    created_utc = "2026-11-30T00:00:00+00:00"
    count = analytics_topics.write_topic_assignments_file(
        str(tmp_path), df, topic_labels=[0, 0, 1], topic_keywords=["a", "b"],
        analysis_run_id="run-1", created_utc_iso=created_utc,
    )
    assert count == 3
    payload = json.loads((tmp_path / "topic_assignments.json").read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1
    assert payload["analysis_run_id"] == "run-1"
    assert payload["created_utc"] == created_utc
    assert payload["topics"] == [
        {"channel": "chanA", "topic_index": 0, "keywords": "a"},
        {"channel": "chanA", "topic_index": 1, "keywords": "b"},
        {"channel": "chanB", "topic_index": 0, "keywords": "a"},
        {"channel": "chanB", "topic_index": 1, "keywords": "b"},
    ]
    assert payload["assignments"] == [
        {"id": 11, "channel": "chanA", "topic_index": 0},
        {"id": 12, "channel": "chanB", "topic_index": 0},
        {"id": 13, "channel": "chanA", "topic_index": 1},
    ]
