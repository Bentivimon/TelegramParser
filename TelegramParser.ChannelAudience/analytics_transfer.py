"""Z1-OFFLINE-DMZ - read/decrypt side of the collection-tier -> analytics-
tier transfer written by TelegramParser.ServerPy/analytics_transfer.py.
See that module's docstring for the full design (why this exists, the
write-once + SHA-256/512 manifest pattern, what the encryption does and
does not fully satisfy) and docs/security_policy.md's "Offline-first /
DMZ separation" section for the honest limitations.

Duplicated into both TelegramParser.ChannelAudience and
TelegramParser.Detection (same convention as analytics_provenance.py)
rather than imported from TelegramParser.ServerPy, since each service
ships its own independent Docker image and dependency set.
"""
from __future__ import annotations

import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

DATA_SUFFIX = ".csv.enc"


class AnalyticsTransferError(Exception):
    """Raised if ANALYTICS_TRANSFER_KEY is not set, or decryption fails
    (wrong/missing key, or the file is corrupted/tampered)."""


def _fernet() -> Fernet:
    key = os.getenv("ANALYTICS_TRANSFER_KEY")
    if not key:
        raise AnalyticsTransferError(
            "ANALYTICS_TRANSFER_KEY is not set - see .env.example. This key "
            "must match the one TelegramParser.ServerPy/management-app used "
            "to write the transfer file - see docs/security_policy.md's "
            "Offline-first / DMZ section."
        )
    return Fernet(key.encode("utf-8"))


def is_encrypted_transfer_file(path: str) -> bool:
    """True for a path written by analytics_transfer.write_snapshot() (the
    ANALYTICS_TRANSFER_ROOT handoff); false for any other input_path (e.g.
    a plain CSV a user points this service at manually), which is read as
    before this feature existed - this module changes behaviour only for
    paths it recognizes as its own."""
    return str(path).endswith(DATA_SUFFIX)


def read_snapshot_bytes(path: str) -> bytes:
    """Reads and decrypts a transfer file, returning the plaintext CSV
    bytes. Raises AnalyticsTransferError on a missing key or a decryption
    failure (wrong key, or the ciphertext is corrupted/tampered - Fernet
    authenticates the ciphertext, so tampering is detected, not silently
    accepted)."""
    ciphertext = Path(path).read_bytes()
    try:
        return _fernet().decrypt(ciphertext)
    except InvalidToken as exc:
        raise AnalyticsTransferError(
            f"failed to decrypt transfer file {path} - wrong "
            "ANALYTICS_TRANSFER_KEY, or the file is corrupted/tampered"
        ) from exc
