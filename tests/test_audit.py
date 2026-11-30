"""Z1-AUDIT-ACCESS / P1-IB-AUDIT

Operation/access/export audit log, log-integrity protection via a hash
chain (see TelegramParser.ServerPy/audit_log.py's module docstring for the
full design and its known limitations - no RBAC yet, no external anchor).

Like tests/test_worm.py, this is a REAL test: it exercises
audit_log.verify_chain_rows() directly against plain dict fixtures, with no
Docker/Postgres/Telegram dependency - the hash-chain math is a pure
function precisely so it can be tested this way.
"""
import audit_log


def _build_chain(n):
    """Build a valid, self-consistent chain of n rows, exactly the way
    AuditLogRepository.append() would (see repositories.py)."""
    rows = []
    prev_hash = audit_log.GENESIS_HASH
    for i in range(n):
        occurred_at = f"2026-11-26T12:00:0{i}+00:00"
        actor = "api-key"
        operation = "stats_query"
        resource = f"senders#{i}"
        status = "success"
        detail = f"rows={i}"
        row_hash = audit_log.compute_hash(occurred_at, actor, operation, resource, status, detail, prev_hash)
        rows.append({
            "Id": i + 1,
            "OccurredAtUtc": occurred_at,
            "Actor": actor,
            "Operation": operation,
            "Resource": resource,
            "Status": status,
            "Detail": detail,
            "PrevHash": prev_hash,
            "Hash": row_hash,
        })
        prev_hash = row_hash
    return rows


def test_valid_chain_has_no_violations():
    rows = _build_chain(5)
    violations = audit_log.verify_chain_rows(rows)
    assert violations == []


def test_empty_chain_has_no_violations():
    assert audit_log.verify_chain_rows([]) == []


def test_first_row_prev_hash_must_be_genesis():
    rows = _build_chain(1)
    rows[0]["PrevHash"] = "f" * 64  # not GENESIS_HASH, and the hash was computed with GENESIS_HASH
    violations = audit_log.verify_chain_rows(rows)
    reasons = {(v.row_id, v.reason) for v in violations}
    # both: the stored Hash no longer matches (it was computed with GENESIS_HASH,
    # not this PrevHash) and the chain-start invariant is broken.
    assert (1, "hash mismatch") in reasons
    assert (1, "prev_hash mismatch") in reasons


def test_tampered_field_is_detected_as_hash_mismatch():
    """Editing any field of a row (without recomputing its Hash) must be
    caught - this is the log-integrity-protection guarantee. Note: because
    PrevHash chaining is keyed on the row's *stored* Hash (not a
    recomputation), a single in-place field edit that leaves Hash/PrevHash
    untouched is caught right at the tampered row, but does not by itself
    cascade into a prev_hash mismatch on the next row - that is exactly
    what the "rewrite the whole table consistently" limitation in
    audit_log.py's module docstring is about: an attacker who also fixes up
    Hash after editing a field would defeat this row-level check too, which
    is why there is no external anchor-free way to fully close this gap."""
    rows = _build_chain(3)
    rows[1]["Detail"] = "rows=9999"  # tampered, Hash (and PrevHash) left stale

    violations = audit_log.verify_chain_rows(rows)
    reasons = {(v.row_id, v.reason) for v in violations}
    assert (2, "hash mismatch") in reasons
    assert not any(v.row_id == 1 for v in violations)
    assert not any(v.row_id == 3 for v in violations)


def test_deleted_row_is_detected_as_prev_hash_mismatch():
    """Deleting a row outright (rather than editing it) must also be
    caught: the next row's PrevHash no longer matches what remains."""
    rows = _build_chain(4)
    del rows[1]  # remove the second row entirely; Ids/order of the rest untouched

    violations = audit_log.verify_chain_rows(rows)
    reasons = {(v.row_id, v.reason) for v in violations}
    # row 1's Hash is still fine, but row 3 (originally chained after row 2)
    # now has a PrevHash that doesn't match row 1's Hash.
    assert (3, "prev_hash mismatch") in reasons
    assert not any(v.row_id == 1 for v in violations)


def test_reordered_rows_are_detected():
    """Swapping the order two rows are verified in (without renumbering
    Id) must be caught, since each PrevHash commits to a specific
    predecessor, not just "some earlier row"."""
    rows = _build_chain(3)
    rows[0], rows[1] = rows[1], rows[0]

    violations = audit_log.verify_chain_rows(rows)
    assert len(violations) > 0


def test_canonical_row_changes_with_every_field():
    """Sanity check on the serialization itself: no two distinct inputs
    among these should collide onto the same canonical string / hash."""
    base = ("2026-11-26T12:00:00+00:00", "api-key", "stats_query", "senders", "success", "rows=1", audit_log.GENESIS_HASH)
    variants = [
        ("2026-11-26T12:00:01+00:00",) + base[1:],
        (base[0], "other-actor") + base[2:],
        (base[0], base[1], "collect") + base[3:],
        (base[0], base[1], base[2], "other-resource") + base[4:],
        (base[0], base[1], base[2], base[3], "error") + base[5:],
        (base[0], base[1], base[2], base[3], base[4], "rows=2", base[6]),
        (base[0], base[1], base[2], base[3], base[4], base[5], "f" * 64),
    ]
    base_hash = audit_log.compute_hash(*base)
    hashes = {base_hash}
    for v in variants:
        h = audit_log.compute_hash(*v)
        assert h not in hashes, f"collision for variant {v}"
        hashes.add(h)


def test_resource_and_detail_may_be_none():
    """Resource/Detail are nullable columns - the hashing must still work
    (and still be deterministic) when they are None."""
    h1 = audit_log.compute_hash("2026-11-26T12:00:00+00:00", "api-key", "qr_start", None, "success", None, audit_log.GENESIS_HASH)
    h2 = audit_log.compute_hash("2026-11-26T12:00:00+00:00", "api-key", "qr_start", None, "success", None, audit_log.GENESIS_HASH)
    assert h1 == h2
    row = {
        "Id": 1, "OccurredAtUtc": "2026-11-26T12:00:00+00:00", "Actor": "api-key",
        "Operation": "qr_start", "Resource": None, "Status": "success", "Detail": None,
        "PrevHash": audit_log.GENESIS_HASH, "Hash": h1,
    }
    assert audit_log.verify_chain_rows([row]) == []
