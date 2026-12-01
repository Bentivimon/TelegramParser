"""Z1-OFFLINE-DMZ - TelegramParser.ServerPy/analytics_transfer.py (the
write side management-app uses) round-tripped against
TelegramParser.ChannelAudience/analytics_transfer.py (the read side both
analytics services use - TelegramParser.Detection's copy is byte-for-byte
identical, same convention as analytics_provenance.py not being tested
twice). See both modules' docstrings for the full design.

The write side is loaded via importlib by explicit file path, NOT a
plain `import analytics_transfer`, because two same-named modules exist
in this repo (TelegramParser.ServerPy's write side here, and the
identical TelegramParser.ChannelAudience/TelegramParser.Detection read
side) and conftest.py puts TelegramParser.ChannelAudience on sys.path
for test_analytics_topics.py's sake - a plain import in this file would
silently resolve to the read side (no write_snapshot() there) instead.
This collision is a test-runner-only artifact of conftest.py combining
every service's directory on one sys.path; it has no effect on
production, where each service's Docker image only ever contains its
own copy of this filename.
"""
import csv
import importlib.util
import io
import os
import uuid
from datetime import datetime, timezone

import pytest

import analytics_transfer as read_side  # TelegramParser.ChannelAudience's copy

_SERVERPY_DIR = os.path.join(os.path.dirname(__file__), "..", "TelegramParser.ServerPy")


def _load_write_side():
    spec = importlib.util.spec_from_file_location(
        "analytics_transfer_write_side", os.path.join(_SERVERPY_DIR, "analytics_transfer.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


write_side = _load_write_side()


class _FakeComment:
    """Duck-types a models.Comment ORM instance - analytics_transfer.py
    only reads attributes, never imports the real model (see its
    _row_dict() docstring), so a plain object with these attributes set
    is indistinguishable to it from the real thing."""

    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)


def _sample_comments():
    return [
        _FakeComment(Id=1, ChannelUserName="chanA", PostId=10, CommentId=1,
                     CommentDate=datetime(2026, 1, 1, tzinfo=timezone.utc),
                     CommentText="hello", SenderId=111, Country="UK",
                     CollectionId=uuid.UUID(int=0)),
        _FakeComment(Id=2, ChannelUserName="chanA", PostId=10, CommentId=2,
                     CommentDate=datetime(2026, 1, 2, tzinfo=timezone.utc),
                     CommentText="world", SenderId=112, Country="UK",
                     CollectionId=None),
    ]


@pytest.fixture
def transfer_env(tmp_path, monkeypatch):
    key = write_side.Fernet.generate_key().decode("utf-8")
    monkeypatch.setenv("ANALYTICS_TRANSFER_KEY", key)
    monkeypatch.setattr(write_side, "TRANSFER_ROOT", tmp_path)
    return tmp_path


def test_write_snapshot_round_trips_through_read_side(transfer_env):
    manifest = write_side.write_snapshot(_sample_comments(), actor="test")
    data_path = transfer_env / manifest["data_file"]
    assert data_path.exists()
    assert manifest["row_count"] == 2
    assert read_side.is_encrypted_transfer_file(str(data_path))

    plaintext = read_side.read_snapshot_bytes(str(data_path))
    rows = list(csv.DictReader(io.StringIO(plaintext.decode("utf-8"))))
    assert len(rows) == 2
    assert rows[0]["ChannelUserName"] == "chanA"
    assert rows[0]["Id"] == "1"
    assert rows[0]["CollectionId"] == str(uuid.UUID(int=0))
    assert rows[1]["CollectionId"] == ""  # None -> empty string, not the literal "None"


def test_ciphertext_hash_in_manifest_matches_file_on_disk(transfer_env):
    manifest = write_side.write_snapshot(_sample_comments(), actor="test")
    data_path = transfer_env / manifest["data_file"]
    sha256, sha512 = write_side._sha(data_path.read_bytes())
    assert sha256 == manifest["sha256_ciphertext"]
    assert sha512 == manifest["sha512_ciphertext"]


def test_write_once_refuses_to_overwrite(transfer_env):
    manifest = write_side.write_snapshot(_sample_comments(), actor="test")
    data_path = transfer_env / manifest["data_file"]
    with pytest.raises(write_side.AnalyticsTransferError):
        write_side._exclusive_write_bytes(data_path, b"anything")


def test_missing_key_raises_clearly(transfer_env, monkeypatch):
    monkeypatch.delenv("ANALYTICS_TRANSFER_KEY", raising=False)
    with pytest.raises(write_side.AnalyticsTransferError):
        write_side.write_snapshot(_sample_comments(), actor="test")


def test_wrong_key_fails_to_decrypt_not_silently_wrong_data(transfer_env, monkeypatch):
    manifest = write_side.write_snapshot(_sample_comments(), actor="test")
    data_path = transfer_env / manifest["data_file"]

    monkeypatch.setenv("ANALYTICS_TRANSFER_KEY", write_side.Fernet.generate_key().decode("utf-8"))
    with pytest.raises(read_side.AnalyticsTransferError):
        read_side.read_snapshot_bytes(str(data_path))


def test_plain_csv_path_is_not_treated_as_encrypted():
    assert read_side.is_encrypted_transfer_file("/app/transfer/manual_export.csv") is False
    assert read_side.is_encrypted_transfer_file("/app/transfer/abc123.csv.enc") is True
