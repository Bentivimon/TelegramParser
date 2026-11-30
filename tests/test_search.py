"""Z3-D31-SEARCH

Real tests (not a skip-stub) for the parts of comment search that do not
need a live Postgres: the free-text query sanitizer (search_query.py) and
the controlled-export catalogue (export_catalog.py) - serialization is a
pure function, and write_export_artifact/verify_export_manifest follow
the same tmp_path-testable WORM pattern as tests/test_worm.py.

What this does NOT test: the actual ranked full-text search
(websearch_to_tsquery/ts_rank against Comments.SearchVector,
sql/migrations/0004_search_index.sql) or its graceful ILIKE fallback when
that migration is missing - both need a live Postgres connection and are
not exercised here. "П3. Пошук p95 <=2s at N<=100k messages" (checklist
§2.3) additionally needs a 100k-message benchmark, which has not been run
- see STAGE_1_RESULTS.md.
"""
import json
import os

import export_catalog
import search_query


# ---- search_query.sanitize_query ----

def test_sanitize_query_trims_and_collapses_whitespace():
    assert search_query.sanitize_query("  hello    world  ") == "hello world"


def test_sanitize_query_strips_control_characters():
    assert search_query.sanitize_query("hello\x01\x02world") == "helloworld"


def test_sanitize_query_caps_length():
    long_query = "a" * 1000
    result = search_query.sanitize_query(long_query)
    assert len(result) == search_query.MAX_QUERY_LENGTH


def test_sanitize_query_none_and_empty():
    assert search_query.sanitize_query(None) == ""
    assert search_query.sanitize_query("") == ""
    assert search_query.is_empty_query(search_query.sanitize_query("   ")) is True


def test_sanitize_query_preserves_normal_text():
    assert search_query.sanitize_query("привіт світ") == "привіт світ"


# ---- export_catalog serialization (pure) ----

def _sample_rows():
    return [
        {"ChannelUserName": "demo", "PostId": 1, "CommentId": 10, "CommentText": "hello"},
        {"ChannelUserName": "demo", "PostId": 1, "CommentId": 11, "CommentText": "world, with comma"},
    ]


def test_serialize_csv_round_trips_via_csv_module():
    import csv
    import io
    fieldnames = ["ChannelUserName", "PostId", "CommentId", "CommentText"]
    data = export_catalog.serialize_csv(_sample_rows(), fieldnames)
    text = data.decode("utf-8")
    reader = csv.DictReader(io.StringIO(text))
    rows = list(reader)
    assert len(rows) == 2
    assert rows[1]["CommentText"] == "world, with comma"


def test_serialize_jsonl_round_trips():
    data = export_catalog.serialize_jsonl(_sample_rows())
    lines = data.decode("utf-8").strip("\n").split("\n")
    assert len(lines) == 2
    parsed = [json.loads(line) for line in lines]
    assert parsed[0]["ChannelUserName"] == "demo"


def test_serialize_jsonl_empty_rows():
    assert export_catalog.serialize_jsonl([]) == b""


def test_serialize_xlsx_produces_nonempty_bytes():
    fieldnames = ["ChannelUserName", "PostId", "CommentId", "CommentText"]
    data = export_catalog.serialize_xlsx(_sample_rows(), fieldnames)
    assert len(data) > 0
    assert data[:2] == b"PK"  # xlsx is a zip container


def test_write_export_artifact_rejects_unsupported_format(tmp_path, monkeypatch):
    monkeypatch.setattr(export_catalog, "EXPORT_CATALOG_ROOT", tmp_path)
    try:
        export_catalog.write_export_artifact(
            export_catalog.new_export_id(), "pdf", _sample_rows(),
            ["ChannelUserName", "PostId", "CommentId", "CommentText"], {})
        assert False, "expected ExportCatalogError"
    except export_catalog.ExportCatalogError:
        pass


# ---- export_catalog write/verify (WORM pattern, tmp_path) ----

def test_write_then_verify_export_ok(tmp_path, monkeypatch):
    monkeypatch.setattr(export_catalog, "EXPORT_CATALOG_ROOT", tmp_path)
    export_id = export_catalog.new_export_id()
    fieldnames = ["ChannelUserName", "PostId", "CommentId", "CommentText"]
    result = export_catalog.write_export_artifact(
        export_id, "csv", _sample_rows(), fieldnames, {"country": "UK"})

    assert result.row_count == 2
    assert os.path.exists(result.export_path)
    assert os.path.exists(result.manifest_path)

    verify = export_catalog.verify_export_manifest(export_id)
    assert verify.ok is True
    assert verify.expected_sha256 == result.sha256


def test_export_artifact_is_read_only(tmp_path, monkeypatch):
    monkeypatch.setattr(export_catalog, "EXPORT_CATALOG_ROOT", tmp_path)
    export_id = export_catalog.new_export_id()
    fieldnames = ["ChannelUserName", "PostId", "CommentId", "CommentText"]
    result = export_catalog.write_export_artifact(
        export_id, "jsonl", _sample_rows(), fieldnames, {})

    assert os.stat(result.export_path).st_mode & 0o777 == 0o444
    assert os.stat(result.manifest_path).st_mode & 0o777 == 0o444


def test_second_write_to_same_export_id_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(export_catalog, "EXPORT_CATALOG_ROOT", tmp_path)
    export_id = export_catalog.new_export_id()
    fieldnames = ["ChannelUserName", "PostId", "CommentId", "CommentText"]
    export_catalog.write_export_artifact(export_id, "csv", _sample_rows(), fieldnames, {})

    try:
        export_catalog.write_export_artifact(export_id, "csv", _sample_rows(), fieldnames, {})
        assert False, "expected ExportCatalogError"
    except export_catalog.ExportCatalogError:
        pass


def test_tampering_is_detected(tmp_path, monkeypatch):
    monkeypatch.setattr(export_catalog, "EXPORT_CATALOG_ROOT", tmp_path)
    export_id = export_catalog.new_export_id()
    fieldnames = ["ChannelUserName", "PostId", "CommentId", "CommentText"]
    result = export_catalog.write_export_artifact(export_id, "csv", _sample_rows(), fieldnames, {})

    os.chmod(result.export_path, 0o644)
    with open(result.export_path, "ab") as f:
        f.write(b"tampered\n")

    verify = export_catalog.verify_export_manifest(export_id)
    assert verify.ok is False
    assert verify.reason == "hash mismatch - possible tampering or corruption"


def test_verify_manifest_on_unknown_export_id(tmp_path, monkeypatch):
    monkeypatch.setattr(export_catalog, "EXPORT_CATALOG_ROOT", tmp_path)
    verify = export_catalog.verify_export_manifest("does-not-exist")
    assert verify.ok is False
    assert verify.reason == "manifest missing"


def test_manifest_records_filters_and_row_count(tmp_path, monkeypatch):
    monkeypatch.setattr(export_catalog, "EXPORT_CATALOG_ROOT", tmp_path)
    export_id = export_catalog.new_export_id()
    fieldnames = ["ChannelUserName", "PostId", "CommentId", "CommentText"]
    filters = {"country": "UK", "language": "uk", "q": "hello"}
    result = export_catalog.write_export_artifact(export_id, "csv", _sample_rows(), fieldnames, filters)

    manifest = json.loads((tmp_path / export_id / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["filters"] == filters
    assert manifest["row_count"] == 2
    assert manifest["format"] == "csv"
    assert manifest["sha256"] == result.sha256
