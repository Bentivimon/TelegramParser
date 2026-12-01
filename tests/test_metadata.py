"""Z2-P2-METADATA / P2-REQUIRED-FIELDS

Required-field registry validation (>=99% of records); unknown senders,
gaps and non-text comments tracked separately - see
docs/metadata_registry.md's `Comments` field dictionary and
TelegramParser.ServerPy/metadata_validation.py's module docstring.

Like tests/test_audit.py and tests/test_worm.py, this is a REAL test: it
exercises metadata_validation.validate_row()/validate_rows() directly
against plain dict fixtures shaped like the raw_rows
telegram_management_service.py actually builds - no Docker/Postgres/
Telegram dependency.
"""
import metadata_validation


def _good_row(**overrides):
    row = {
        "ChannelUserName": "demo_newsfeed",
        "PostId": 1,
        "CommentId": 10,
        "CommentDate": "2026-11-30T12:00:00+00:00",
        "CommentText": "Дякую за новину!",
        "SenderId": 123456,
        "Country": "UK",
    }
    row.update(overrides)
    return row


def test_fully_populated_row_is_valid():
    result = metadata_validation.validate_row(_good_row())
    assert result.ok
    assert result.missing_fields == []
    assert not result.is_unknown_sender
    assert not result.is_non_text


def test_missing_required_field_is_invalid():
    row = _good_row()
    del row["ChannelUserName"]
    result = metadata_validation.validate_row(row)
    assert not result.ok
    assert "ChannelUserName" in result.missing_fields


def test_null_required_field_is_invalid():
    result = metadata_validation.validate_row(_good_row(Country=None))
    assert not result.ok
    assert "Country" in result.missing_fields


def test_empty_string_required_field_is_invalid():
    result = metadata_validation.validate_row(_good_row(ChannelUserName=""))
    assert not result.ok
    assert "ChannelUserName" in result.missing_fields


def test_empty_comment_text_is_non_text_not_invalid():
    """Media-only comment (sticker/photo/voice with no caption) - allowed
    to have an empty CommentText, tracked separately as non_text."""
    result = metadata_validation.validate_row(_good_row(CommentText=""))
    assert result.ok
    assert result.is_non_text


def test_missing_comment_text_key_entirely_is_invalid():
    """Unlike an empty string, CommentText being absent as a key at all
    is a genuine schema violation, not a media-only comment."""
    row = _good_row()
    del row["CommentText"]
    result = metadata_validation.validate_row(row)
    assert not result.ok
    assert "CommentText" in result.missing_fields


def test_unknown_sender_sentinel_is_tracked_not_invalid():
    result = metadata_validation.validate_row(_good_row(SenderId=-1))
    assert result.ok
    assert result.is_unknown_sender


def test_row_key_identifies_post_and_comment():
    result = metadata_validation.validate_row(_good_row(PostId=7, CommentId=99))
    assert "PostId=7" in result.row_key
    assert "CommentId=99" in result.row_key


def test_validate_rows_summary_counts():
    rows = [
        _good_row(CommentId=1),
        _good_row(CommentId=2, SenderId=-1),           # unknown sender, still valid
        _good_row(CommentId=3, CommentText=""),         # non-text, still valid
        _good_row(CommentId=4, Country=None),            # invalid
    ]
    summary = metadata_validation.validate_rows(rows)
    assert summary.total == 4
    assert summary.valid_count == 3
    assert summary.invalid_count == 1
    assert summary.unknown_sender_count == 1
    assert summary.non_text_count == 1
    assert len(summary.violations) == 1
    assert "CommentId=4" in summary.violations[0]["row_key"]


def test_validate_rows_empty_list():
    summary = metadata_validation.validate_rows([])
    assert summary.total == 0
    assert summary.valid_fraction == 1.0
    assert summary.violations == []


def test_valid_fraction_matches_p2_target_shape():
    """Not a certified measurement (that needs a real control sample -
    see STAGE_1_RESULTS.md) - just checks the ratio this metric would
    actually be read from is computed correctly."""
    rows = [_good_row(CommentId=i) for i in range(99)] + [_good_row(CommentId=100, SenderId=None)]
    summary = metadata_validation.validate_rows(rows)
    assert summary.valid_fraction == 99 / 100


def test_write_validation_manifest_round_trips(tmp_path):
    import json
    summary = metadata_validation.validate_rows([_good_row(CommentId=1), _good_row(CommentId=2, Country=None)])
    manifest_path = metadata_validation.write_validation_manifest(tmp_path, summary, actor="test")
    assert manifest_path.exists()
    with open(manifest_path, encoding="utf-8") as f:
        data = json.load(f)
    assert data["total"] == 2
    assert data["invalid_count"] == 1
    assert data["actor"] == "test"


def test_write_validation_manifest_is_write_once(tmp_path):
    summary = metadata_validation.validate_rows([_good_row()])
    metadata_validation.write_validation_manifest(tmp_path, summary, actor="test")
    # A second write to the same directory must not raise and must not
    # overwrite the first manifest (same write-once guarantee as
    # raw_storage.py) - write_validation_manifest swallows the
    # FileExistsError rather than propagating it, so collection does not
    # fail over a duplicate-manifest situation that should not occur in
    # practice (each collection_id's directory is unique).
    import json
    original_mtime = (tmp_path / metadata_validation.MANIFEST_FILENAME).stat().st_mtime
    metadata_validation.write_validation_manifest(tmp_path, summary, actor="someone-else")
    with open(tmp_path / metadata_validation.MANIFEST_FILENAME, encoding="utf-8") as f:
        data = json.load(f)
    assert data["actor"] == "test"  # unchanged - the first write won
