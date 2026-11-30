"""Z2-P2-METADATA / P2-REQUIRED-FIELDS

Required-field registry validation (>=99% of records); unknown senders, gaps and non-text comments tracked separately.

Status: not yet implemented - the underlying capability does not exist in
the application yet (see docs/requirements_traceability.csv and
STAGE_1_RESULTS.md). This stub exists so `pytest tests/` runs green today
and so CI has a place to light up a real test the moment the capability is
built, rather than someone inventing a passing test around nothing.
"""
import pytest


@pytest.mark.skip(reason="Z2-P2-METADATA / P2-REQUIRED-FIELDS: not yet implemented - see docs/requirements_traceability.csv")
def test_placeholder():
    raise NotImplementedError
