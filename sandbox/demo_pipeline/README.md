# Demo pipeline

`run_demo.py` is a runnable, end-to-end demo of this project's Stage 1
engineering work (checklist "ТЗ · Sandbox" - "Demo runnable on
synthetic/aggregated data"), using **only** fabricated data from
`sandbox/synthetic_data/generate.py`. No Docker, no Postgres, no
Telegram session needed - it imports `TelegramParser.ServerPy`'s
DB-free modules directly:

```
generate synthetic comments
  -> raw_storage.write_raw_artifact()       (WORM: O_EXCL + chmod 0o444, SHA-256/512 manifest)
  -> raw_storage.verify_manifest()          (tamper/corruption re-check)
  -> language_id.detect_language()          (per comment: uk/ru/en/other/unknown)
  -> text_normalize.normalize_text()        (per comment: Unicode NFC + whitespace cleanup)
  -> export_catalog.write_export_artifact() (controlled export + manifest, Z3-D31-SEARCH)
  -> export_catalog.verify_export_manifest()
```

Run it:

```bash
python sandbox/demo_pipeline/run_demo.py 30         # 30 synthetic comments, cleans up after itself
python sandbox/demo_pipeline/run_demo.py 30 --keep  # leaves the output on disk for inspection
```

Actually run during development (not just syntax-checked) with 30 and 10
rows: every step completed, every verification reported `OK`, and this
run's fabricated template sentences were classified with their expected
language 100% of the time - which is a sanity check on clear-cut,
template-based synthetic text, **not** the certified "П3. LID ≥95%"
accuracy figure the checklist asks for (that needs a real labelled corpus
of actual comments - see `STAGE_1_RESULTS.md`). The demo prints this same
caveat when it runs, so it cannot be mistaken for a certified result.

## What this demo does NOT cover

Needs the full Docker/Postgres stack instead (see `docs/installation.md`):
actual Telegram collection (`telegram_management_service.py`), the
`Comments` table and migrations 0001-0004, `CollectionRuns`/`AuditLog`,
and the ranked full-text search endpoint
(`CommentsRepository.search()`/`GET /comments/search`) - those were
validated separately against a real Postgres instance, not by this
script. See `STAGE_1_RESULTS.md` for what was validated where.

## Mapping to the checklist

| This demo's step | Checklist requirement |
|---|---|
| RAW write + verify | Z1-WORM, Z1-P2-HASHING |
| language_id / text_normalize | Z3-LID-NORMALIZATION |
| export_catalog write + verify | Z3-D31-SEARCH ("controlled export ... with a manifest") |

See `sandbox/tutorials/README.md` for a hands-on walkthrough using
`--keep` to inspect the artifacts this produces.
