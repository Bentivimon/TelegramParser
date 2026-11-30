"""Z1-WORM / Z1-P2-HASHING

Immutable RAW storage: controlled ingestion, no overwrite/delete during the
retention period. Negative tests for attempted modification/deletion, plus
SHA-256/512 manifest + re-verification (tamper detection).

Unlike the other stubs in this directory, this one is a REAL test: it
exercises raw_storage.py directly against a temp directory, with no Docker,
Postgres or Telegram dependency. It is the test referenced by the
Z1-WORM / Z1-P2-HASHING rows in docs/requirements_traceability.csv.
"""
import os
import pytest

import raw_storage


@pytest.fixture
def storage(tmp_path, monkeypatch):
    monkeypatch.setattr(raw_storage, "RAW_STORAGE_ROOT", tmp_path)
    return tmp_path


def _sample_rows():
    return [
        {"ChannelUserName": "demo", "PostId": 1, "CommentId": 10, "CommentText": "hello"},
        {"ChannelUserName": "demo", "PostId": 1, "CommentId": 11, "CommentText": "world"},
    ]


def test_write_then_verify_ok(storage):
    cid = raw_storage.new_collection_id()
    result = raw_storage.write_raw_artifact(cid, "demo", "UK", 10, 20, _sample_rows())

    assert result.row_count == 2
    assert os.path.exists(result.raw_path)
    assert os.path.exists(result.manifest_path)

    verify = raw_storage.verify_manifest(cid)
    assert verify.ok is True
    assert verify.expected_sha256 == result.sha256


def test_raw_file_and_manifest_are_read_only(storage):
    cid = raw_storage.new_collection_id()
    result = raw_storage.write_raw_artifact(cid, "demo", "UK", 10, 20, _sample_rows())

    raw_mode = os.stat(result.raw_path).st_mode & 0o777
    manifest_mode = os.stat(result.manifest_path).st_mode & 0o777
    assert raw_mode == 0o444
    assert manifest_mode == 0o444


def test_second_write_to_same_collection_id_is_rejected(storage):
    """The core overwrite-prevention guarantee: writing to an existing
    collection_id must fail loudly, never silently replace the RAW file."""
    cid = raw_storage.new_collection_id()
    raw_storage.write_raw_artifact(cid, "demo", "UK", 10, 20, _sample_rows())

    with pytest.raises(raw_storage.RawStorageError):
        raw_storage.write_raw_artifact(cid, "demo", "UK", 10, 20, _sample_rows())


def test_tampering_is_detected_by_verify_manifest(storage):
    cid = raw_storage.new_collection_id()
    result = raw_storage.write_raw_artifact(cid, "demo", "UK", 10, 20, _sample_rows())

    # Simulate tampering: a real attacker would also need to defeat the 0o444
    # permission (and, ideally, OS-level immutability - see raw_storage.py's
    # module docstring for what is and isn't enforced today). Here we bypass
    # that deliberately to test the *detection* half of WORM in isolation.
    os.chmod(result.raw_path, 0o644)
    with open(result.raw_path, "ab") as f:
        f.write(b"tampered\n")

    verify = raw_storage.verify_manifest(cid)
    assert verify.ok is False
    assert verify.reason == "hash mismatch - possible tampering or corruption"


def test_verify_all_reports_every_stored_run(storage):
    cid1 = raw_storage.new_collection_id()
    cid2 = raw_storage.new_collection_id()
    raw_storage.write_raw_artifact(cid1, "demo", "UK", 10, 20, _sample_rows())
    raw_storage.write_raw_artifact(cid2, "demo2", "RU", 5, 5, [])

    results = {r.collection_id: r for r in raw_storage.verify_all()}
    assert set(results) == {cid1, cid2}
    assert all(r.ok for r in results.values())


def test_verify_manifest_on_unknown_collection_id(storage):
    verify = raw_storage.verify_manifest("does-not-exist")
    assert verify.ok is False
    assert verify.reason == "manifest missing"
