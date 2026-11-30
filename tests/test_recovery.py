"""Z1-BACKUP

Daily incremental + weekly full backup existence and an actual timed restore drill (RPO <=24h, RTO <=4h).

Status: not yet implemented - the underlying capability does not exist in
the application yet (see docs/requirements_traceability.csv and
STAGE_1_RESULTS.md). This stub exists so `pytest tests/` runs green today
and so CI has a place to light up a real test the moment the capability is
built, rather than someone inventing a passing test around nothing.
"""
import pytest


@pytest.mark.skip(reason="Z1-BACKUP: not yet implemented - see docs/requirements_traceability.csv")
def test_placeholder():
    raise NotImplementedError
