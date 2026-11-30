#!/usr/bin/env python3
"""TZ-Sandbox: end-to-end demo on synthetic data only.

Ties together the DB-free parts of this project's Stage 1 engineering
work into one runnable script, on fabricated data (see
sandbox/synthetic_data/generate.py) - no real Telegram session, no
Postgres, no Docker required:

  generate synthetic comments
    -> raw_storage.write_raw_artifact()      (WORM + SHA-256/512 manifest)
    -> raw_storage.verify_manifest()         (tamper/corruption check)
    -> language_id.detect_language()         (per comment)
    -> text_normalize.normalize_text()       (per comment)
    -> export_catalog.write_export_artifact()(controlled export + manifest)
    -> export_catalog.verify_export_manifest()

What this demo does NOT exercise (needs the full Docker/Postgres stack,
see docs/installation.md): actual Telegram collection, the Comments table
and its migrations, CollectionRuns/AuditLog, and the ranked full-text
search endpoint (CommentsRepository.search()) - those were validated
separately (see STAGE_1_RESULTS.md), not by this script.

Run: `python sandbox/demo_pipeline/run_demo.py [n_comments] [--keep]`
(`--keep` leaves the demo's raw_storage/export_catalog directories on
disk afterwards for inspection instead of cleaning them up - see
sandbox/tutorials/README.md for a suggested hands-on exercise using it.)

Actually run (not just syntax-checked) during development with 30 and 10
synthetic rows: both completed all 5 steps, every verification reported
OK, and 100% of this run's fabricated template sentences were classified
with their expected language (a sanity check on clear-cut synthetic text,
not the certified П3 accuracy figure - see step [3/5]'s own printed note).
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

# Make TelegramParser.ServerPy's modules importable without installing
# this project as a package - mirrors tests/conftest.py's approach.
_REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO_ROOT / "TelegramParser.ServerPy"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "synthetic_data"))

import export_catalog  # noqa: E402
import language_id  # noqa: E402
import raw_storage  # noqa: E402
import text_normalize  # noqa: E402
from generate import generate_synthetic_comment_dicts  # noqa: E402


def run(n_comments: int, keep: bool) -> int:
    demo_root = Path(tempfile.mkdtemp(prefix="telegramparser_sandbox_"))
    raw_storage.RAW_STORAGE_ROOT = demo_root / "raw_storage"
    export_catalog.EXPORT_CATALOG_ROOT = demo_root / "export_catalog"

    print(f"[1/5] Generating {n_comments} synthetic comments (seeded, reproducible)...")
    rows = generate_synthetic_comment_dicts(n_comments)
    print(f"      -> {len(rows)} rows generated (fabricated text, fake channels/senders)")

    print("[2/5] Writing RAW artifact (WORM: O_EXCL + chmod 0o444) + SHA-256/512 manifest...")
    collection_id = raw_storage.new_collection_id()
    raw_rows = [{k: v for k, v in r.items() if k != "expected_language"} for r in rows]
    write_result = raw_storage.write_raw_artifact(
        collection_id, "demo_newsfeed", "UK", posts_requested=50,
        comments_requested=n_comments, raw_rows=raw_rows)
    print(f"      -> collection_id={collection_id}")
    print(f"      -> sha256={write_result.sha256[:16]}...")

    verify = raw_storage.verify_manifest(collection_id)
    status = "OK" if verify.ok else f"FAILED ({verify.reason})"
    print(f"      -> re-verification: {status}")
    if not verify.ok:
        return 1

    print("[3/5] Running language_id.detect_language() + text_normalize.normalize_text()...")
    enriched = []
    correct = 0
    lang_counts: dict[str, int] = {}
    for r in rows:
        result = language_id.detect_language(r["CommentText"])
        normalized = text_normalize.normalize_text(r["CommentText"])
        lang_counts[result.code] = lang_counts.get(result.code, 0) + 1
        if result.code == r["expected_language"]:
            correct += 1
        enriched.append({**r, "DetectedLanguage": result.code,
                          "Confidence": result.confidence, "NormalizedText": normalized})
    accuracy = correct / len(rows) if rows else 0.0
    print(f"      -> language distribution: {lang_counts}")
    print(f"      -> agreement with this synthetic dataset's known ground truth: "
          f"{correct}/{len(rows)} ({accuracy:.1%})")
    print("      -> NOTE: this is a sanity check on fabricated, template-based text, not")
    print("         the certified 'П3. LID >=95%' measurement (that needs a real labelled")
    print("         corpus of actual comments - see STAGE_1_RESULTS.md).")

    print("[4/5] Writing controlled export (CSV + manifest) via export_catalog...")
    export_id = export_catalog.new_export_id()
    fieldnames = ["ChannelUserName", "PostId", "CommentId", "CommentDate", "CommentText",
                  "NormalizedText", "SenderId", "Country", "DetectedLanguage", "Confidence"]
    export_result = export_catalog.write_export_artifact(
        export_id, "csv", enriched, fieldnames,
        filters={"demo": True, "n_comments": n_comments}, actor="sandbox-demo")
    print(f"      -> export_id={export_id}, row_count={export_result.row_count}")
    print(f"      -> sha256={export_result.sha256[:16]}...")

    export_verify = export_catalog.verify_export_manifest(export_id)
    status = "OK" if export_verify.ok else f"FAILED ({export_verify.reason})"
    print(f"      -> re-verification: {status}")
    if not export_verify.ok:
        return 1

    print("[5/5] Done.")
    if keep:
        print(f"      Demo artifacts kept at: {demo_root}")
        print(f"      (raw_storage/{collection_id}/, export_catalog/{export_id}/)")
    else:
        shutil.rmtree(demo_root, ignore_errors=True)
        print("      Demo artifacts cleaned up (pass --keep to inspect them).")

    return 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    n = int(args[0]) if args else 30
    keep_flag = "--keep" in sys.argv[1:]
    sys.exit(run(n, keep_flag))
