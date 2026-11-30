# Tutorials

A hands-on walkthrough of `sandbox/demo_pipeline/run_demo.py`, intended as
the checklist's "training scenario" - no Docker, no Postgres, no real
data, just a Python environment with this repo's
`TelegramParser.ServerPy/requirements.txt` installed (only `openpyxl` is
actually needed for this specific walkthrough).

## 1. Run the demo and keep its output

```bash
python sandbox/demo_pipeline/run_demo.py 30 --keep
```

Note the `collection_id` and `export_id` it prints, and the directory
printed at the end (`Demo artifacts kept at: ...`).

## 2. Inspect what WORM actually produced

```bash
cd <the directory printed above>
cat raw_storage/<collection_id>/manifest.json
ls -l raw_storage/<collection_id>/
```

Notice both files are mode `444` (read-only) - try overwriting the raw
file directly (`echo x >> raw_storage/<collection_id>/raw_comments.jsonl`)
and see the shell refuse it (permission denied). This is the *secondary*
deterrent (defense in depth); the *primary* overwrite-prevention guarantee
is that no code path in this project ever opens an existing artifact path
for writing (`O_CREAT|O_EXCL`) - see `raw_storage.py`'s module docstring
for why that distinction matters.

## 3. See tamper detection catch a change

```bash
chmod 644 raw_storage/<collection_id>/raw_comments.jsonl
echo '{"tampered": true}' >> raw_storage/<collection_id>/raw_comments.jsonl
python3 -c "
import sys; sys.path.insert(0, '<repo>/TelegramParser.ServerPy')
import raw_storage
raw_storage.RAW_STORAGE_ROOT = __import__('pathlib').Path('raw_storage')
print(raw_storage.verify_manifest('<collection_id>'))
"
```

This should print `ok=False, reason='hash mismatch - possible tampering or
corruption'` - the same check `tests/test_worm.py` runs automatically, now
seen by hand.

## 4. Read the controlled export and its manifest

```bash
cat export_catalog/<export_id>/export.csv
cat export_catalog/<export_id>/manifest.json
```

Note the manifest's `filters` field - in a real export via `GET
/comments/search/export` this records the actual query filters used, so a
delivered export file can later be matched back to the search that
produced it (see `docs/metadata_registry.md`'s "Search" section).

## 5. Read the source, in this order

1. `sandbox/synthetic_data/generate.py` - the fabricated data.
2. `TelegramParser.ServerPy/raw_storage.py` - WORM + hashing.
3. `TelegramParser.ServerPy/language_id.py` and `text_normalize.py` - LID
   and cleanup.
4. `TelegramParser.ServerPy/export_catalog.py` - controlled export.
5. `sandbox/demo_pipeline/run_demo.py` - how they fit together.

Each module's own docstring explains what it guarantees and what it
deliberately does not (documented limitations, not silent gaps) - that
framing is intentional throughout this project and worth noticing as a
pattern, not just reading past.

See also `docs/user_guide.md` for the current (real Docker/Postgres
stack) operator-facing guide, and `education/methodological_guide.md` for
how this tutorial maps onto the Stage 1 checklist.
