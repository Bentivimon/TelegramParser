"""Z1-P2-HASHING / Z1-CHAIN-OF-CUSTODY / P2-INTEGRITY

SHA-256/512 manifest + re-verification of RAW artifacts; negative tests that reliably detect tampering (100% target).

Status: not yet implemented - the underlying capability does not exist in
the application yet (see docs/requirements_traceability.csv and
STAGE_1_RESULTS.md). This stub exists so `pytest tests/` runs green today
and so CI has a place to light up a real test the moment the capability is
built, rather than someone inventing a passing test around nothing.
"""
import pytest


@pytest.mark.skip(reason="Z1-P2-HASHING / Z1-CHAIN-OF-CUSTODY / P2-INTEGRITY: not yet implemented - see docs/requirements_traceability.csv")
def test_placeholder():
    raise NotImplementedError
