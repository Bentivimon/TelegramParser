"""Z1-AUDIT-ANCHOR

External anchor for the AuditLog hash chain (see
TelegramParser.ServerPy/audit_anchor.py's module docstring for the full
design and what it does/doesn't protect against).

Like tests/test_audit.py, this exercises the pure hash-chain math
(audit_anchor.verify_anchor_chain / verify_against_audit_log) directly
against in-memory fixtures - no filesystem, Docker, or Postgres
dependency, so write_checkpoint()'s actual file I/O (and
write_anchor_checkpoint.py / verify_anchor_chain.py's DB access) are
deliberately NOT exercised here; those need a live container the same
way tests/test_recovery.py's restore drill does, and are left for the
manual end-to-end verification pass rather than this pytest suite.
"""
import audit_anchor


def _build_anchor_chain(n):
    """n checkpoints, each anchoring AuditLog.Id=i+1 with a made-up Hash -
    exactly the shape write_checkpoint() would produce, built directly so
    this stays DB-free."""
    checkpoints = []
    prev_anchor_hash = audit_anchor.GENESIS_ANCHOR_HASH
    for i in range(n):
        audit_log_id = i + 1
        audit_log_hash = f"{'a' * 63}{i}"  # distinct per checkpoint, 64 hex-ish chars
        row_count = audit_log_id
        cp = audit_anchor.build_checkpoint(i, audit_log_id, audit_log_hash, row_count, prev_anchor_hash)
        checkpoints.append(cp)
        prev_anchor_hash = cp.anchor_hash
    return checkpoints


def test_valid_anchor_chain_has_no_violations():
    checkpoints = _build_anchor_chain(4)
    assert audit_anchor.verify_anchor_chain(checkpoints) == []


def test_empty_anchor_chain_has_no_violations():
    assert audit_anchor.verify_anchor_chain([]) == []


def test_tampered_checkpoint_field_is_detected():
    checkpoints = _build_anchor_chain(3)
    checkpoints[1] = audit_anchor.Checkpoint(
        **{**checkpoints[1].to_dict(), "row_count": 999999},
    )
    violations = audit_anchor.verify_anchor_chain(checkpoints)
    reasons = {(v.seq, v.reason) for v in violations}
    assert (1, "anchor hash mismatch") in reasons


def test_deleted_checkpoint_breaks_the_chain():
    checkpoints = _build_anchor_chain(4)
    del checkpoints[1]
    violations = audit_anchor.verify_anchor_chain(checkpoints)
    reasons = {(v.seq, v.reason) for v in violations}
    assert (2, "prev anchor hash mismatch") in reasons
    assert not any(v.seq == 0 for v in violations)


def test_round_trip_through_to_dict():
    """Checkpoint.to_dict() / Checkpoint(**d) is how read_all_checkpoints()
    reconstructs a checkpoint from its JSON file - make sure that path
    doesn't silently change any field or the hash it covers."""
    cp = _build_anchor_chain(1)[0]
    rebuilt = audit_anchor.Checkpoint(**cp.to_dict())
    assert rebuilt == cp
    assert audit_anchor.verify_anchor_chain([rebuilt]) == []


def test_audit_log_still_matching_has_no_violations():
    checkpoints = _build_anchor_chain(3)
    live_hashes = {cp.audit_log_id: cp.audit_log_hash for cp in checkpoints}
    assert audit_anchor.verify_against_audit_log(checkpoints, live_hashes) == []


def test_rewritten_audit_log_row_is_detected():
    """The actual tamper scenario this module exists for: AuditLog.Id=2's
    Hash in the live table no longer matches what was anchored - as it
    would if the whole table had been deleted and recreated with
    self-consistent-but-different hashes."""
    checkpoints = _build_anchor_chain(3)
    live_hashes = {cp.audit_log_id: cp.audit_log_hash for cp in checkpoints}
    live_hashes[2] = "f" * 64  # rewritten after the checkpoint anchored it

    violations = audit_anchor.verify_against_audit_log(checkpoints, live_hashes)
    reasons = {(v.seq, v.reason) for v in violations}
    assert (1, "audit log hash mismatch") in reasons  # checkpoints[1] anchors Id=2
    assert not any(v.seq in (0, 2) for v in violations)


def test_deleted_audit_log_row_is_detected():
    checkpoints = _build_anchor_chain(3)
    live_hashes = {cp.audit_log_id: cp.audit_log_hash for cp in checkpoints}
    del live_hashes[3]  # the row AuditLog.Id=3 was deleted outright

    violations = audit_anchor.verify_against_audit_log(checkpoints, live_hashes)
    reasons = {(v.seq, v.reason) for v in violations}
    assert (2, "audit log row missing") in reasons  # checkpoints[2] anchors Id=3


def test_anchor_hash_changes_with_every_field():
    base = (0, 1, "a" * 64, 1, "2026-11-30T12:00:00+00:00", audit_anchor.GENESIS_ANCHOR_HASH)
    variants = [
        (1,) + base[1:],
        (base[0], 2) + base[2:],
        (base[0], base[1], "b" * 64) + base[3:],
        (base[0], base[1], base[2], 2) + base[4:],
        (base[0], base[1], base[2], base[3], "2026-11-30T12:00:01+00:00", base[5]),
        (base[0], base[1], base[2], base[3], base[4], "f" * 64),
    ]
    base_hash = audit_anchor.compute_anchor_hash(*base)
    hashes = {base_hash}
    for v in variants:
        h = audit_anchor.compute_anchor_hash(*v)
        assert h not in hashes, f"collision for variant {v}"
        hashes.add(h)
