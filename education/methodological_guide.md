# Methodological guide

Status: covers the *methodology* behind `sandbox/` - what it is for, what
it demonstrates, and how to extend it. The 10-seat laboratory
setup/equipment document itself (checklist §7, "Лабораторія на 10 місць")
is a separate institutional deliverable, not produced in this repo.

## Purpose

`sandbox/` exists to let someone who has never touched this codebase
understand, by running real code on safe fabricated data, what the Stage
1 engineering work (`З1`-`З3` in `docs/requirements.md`) actually does -
without needing Telegram credentials, a live database, or access to any
real collected data. That is also why it is a *public-repo-safe* teaching
tool: see `SECURITY.md` on what must never appear here.

## Learning objectives, mapped to what you'll actually touch

1. **Provenance and tamper-evidence without trusting the OS** (Z1-WORM,
   Z1-P2-HASHING). Working with `raw_storage.py` through the tutorial's
   step 2-3 shows the difference between a *deterrent* (chmod 444 -
   stops an accidental `>>`) and a *guarantee* (O_CREAT|O_EXCL - stops
   every code path in this project from ever reopening an existing
   artifact for writing, even running as root) - and why hashing+
   re-verification is a detection mechanism, not a prevention one.
2. **Why "determine the language" is not one problem** (Z3-LID-
   NORMALIZATION). `language_id.py`'s module docstring explains a
   concrete design trade-off: a dependency-free heuristic (exclusive
   Cyrillic letters + a short stopword list) versus a trained
   statistical model, and why "offline-first" (Z1) pushed this project
   toward the former for now. Reading `tests/test_lid.py` alongside it
   shows what such a heuristic can and cannot be trusted to get right
   (see its "ambiguous shared vocabulary" test).
3. **An append-only log is only as strong as its chain** (Z1-AUDIT-
   ACCESS, P1-IB-AUDIT). `audit_log.py` and `tests/test_audit.py` (not
   part of this sandbox walkthrough, but worth reading alongside it) show
   a hash-chain audit log and, concretely, the difference between "a
   field was edited" (caught immediately, as a hash mismatch on that row)
   and "a whole row was deleted" (caught on the *next* row, as a
   prev_hash mismatch) - and the chain's real limitation: no external
   anchor, so a privileged attacker with DB access could still rewrite it
   self-consistently.
4. **Controlled export as a first-class artifact, not an afterthought**
   (Z3-D31-SEARCH). `export_catalog.py` applies the same write-once +
   manifest pattern from (1) to query *results*, which is what makes a
   delivered CSV/JSONL/XLSX file provably tied to the filters that
   produced it.

## Suggested exercise sequence (for a lab session)

1. Run `sandbox/tutorials/README.md` steps 1-4 as written.
2. Modify `sandbox/synthetic_data/generate.py` to add a new template
   sentence in a language `language_id.py` is not designed to
   distinguish (e.g. Polish) and predict, before running, whether
   `detect_language()` will call it `"en"` or `"other"` - then check
   against that module's docstring for why.
3. Deliberately break the chain in `tests/test_audit.py` differently than
   the existing tests do (e.g. swap two non-adjacent rows) and predict
   which violations `verify_chain_rows()` will report before running the
   test.
4. Read `docs/requirements_traceability.csv` and pick one row marked
   "not measured yet" - describe, in a paragraph, what evidence (a
   reference corpus, a benchmark, a signed audit protocol) would be
   needed to move it to a certified result. This is deliberately the same
   discipline `STAGE_1_RESULTS.md` asks of this project itself.

See `education/laboratory_examples/README.md` for one of these worked
through as a concrete example.

## Stage 2 groundwork

`experiments/ACIT_2026/` and `experiments/ICTERI_2026/` describe existing
NLP/graph-analytics services in this codebase (`TelegramParser.
ChannelAudience`, `TelegramParser.Detection`) that predate this Stage 1
checklist pass - read those READMEs for what each already does; neither
is wired into the `sandbox/` demo above (they require the live
Docker/Postgres stack, not fabricated data).
