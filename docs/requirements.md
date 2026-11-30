# Requirements (from the Stage 1 GitHub-publication checklist)

Source: `TelegramParser: вимоги до GitHub-репозиторію` checklist (internal,
not in this repo - see `docs/` for the related write-up). Reproduced here
so the requirement set is visible to anyone browsing the public repository,
not only to people with the original Word document. Targets below are
grant commitments (checklist §2.3) - this file does not relax or reinterpret
them; see `STAGE_1_RESULTS.md` for actual measured status.

## 1. Functional components

| Component | What the release must include |
|---|---|
| З1 / D3.1 · WORM | Immutable RAW storage: controlled ingestion, no overwrite/delete during the retention period. Test: attempted modification and deletion. |
| З1 / П2 · Hashing | SHA-256/512 on RAW ingestion, checksum manifest, re-verification and tamper detection. External SHA-256 of an XLSX export does not replace this. |
| З1 · Chain-of-custody | Provenance: source, UTC, collection ID, version, hash, operation, actor/role. RAW → CURATED → ANALYTICS linkage. |
| З1 · Audit & access | Log of operations, access, export, checks; log integrity protection, RBAC. Analytics rule logs kept separately. |
| З1 · Offline-first / infosec | DMZ collection tier separated from isolated analytics tier, secured transfer, encryption, separate key management. Test: analytics with no network. |
| З1 · Backups | Daily incremental + weekly full backups; recovery test (RPO ≤24h, RTO ≤4h). |
| З2 · Telegram API | Publish the existing Telethon/MTProto collection: API ID/hash, QR, 2FA, structured metadata, deduplication. |
| З2 · Collection history | Collection run ID, parameters/bounds, versions, time, status, errors, link to RAW; repeat collections without losing history. |
| З2 / П2 · Metadata | Full required-field registry validation; unknown senders, gaps and non-text comments tracked separately. |
| З3 · LID & normalisation | Automatic language identification; text cleanup, UTC, typing, `thread_id`, TF-IDF/NMF, keywords/topics. |
| З3 / D3.1 · Search | Text and metadata indexes, filters, search; export to a controlled CSV/JSONL/XLSX catalogue with a manifest. |
| ТЗ · Sandbox | Demo runnable on synthetic/aggregated data; training scenario, methodological materials. Include existing NLP/graph analytics from ACIT/ICTERI as Stage 2 groundwork. |

## 2. Acceptance tests and criteria

Targets are from the funding application §2.3, p.4. For each test, the
repository/report should include: code, reference data, methodology,
configuration, release version, date, results and conclusion.

| Indicator | Target | What to include |
|---|---|---|
| П1. Requirement traceability | 100% | Matrix of all requirements → tests → results (`requirements_traceability.csv`); share of requirements with test coverage, and separately, share of passing tests. |
| П1. Metadata/policy registry | Approved | Field dictionary, schemas, infosec/backup/evidentiary policies. Approval confirmation is an internal institutional document, not this repo. |
| П1. Infosec audit | 0 critical findings | Signed audit protocol; public safe-to-share version of results. Check roles, isolation, logs, backups. |
| П2. Collection completeness | ≥95% of posts | Reference control posts with their full available comment set at a fixed point in time. Share of posts collected *completely* - not just posts with ≥1 comment. |
| П2. Required fields | ≥99% of records | Validation of all required fields on a control sample; valid/total count. Rules for non-text messages defined in advance. |
| П2. Integrity | 100% | Manifests + automated checks of unmodified RAW artifacts; separate negative tests that reliably detect tampering. |
| П3. LID | ≥95% | Reference labelled corpus with defined language classes, accuracy = correct/total, confusion matrix; short and mixed-language texts included. |
| П3. Normalisation | ≥98% | Reference input/expected-output pairs; share of records where every checked field normalised correctly. |
| П3. Search | p95 ≤2s at N≤100k | Representative text/metadata/combined queries over 100,000 messages; repeats, hardware description, p95. Dyad-pair inference is not a search test. |
| D3.1. Integration | Collection + WORM + indexes | End-to-end test: ingest → RAW/WORM → hash/provenance → normalisation → indexing → query → controlled export. |

## 3. What a public GitHub repo does *not* by itself satisfy

- A documented 10-seat lab setup and its operating/methodological kit.
- Formal governance and infosec sign-off (approved policies, signed audit
  protocol, interim report).
- Dissemination (indexed publications; outreach events, programmes, photos,
  links).

## Priority order (per checklist)

WORM → hashes & provenance → collection history & audit → LID → search
indexes → sandbox → reproducible П1-П3/D3.1 tests. Publish what already
exists and what is genuinely measured - do not re-claim unconfirmed
metrics (see `STAGE_1_RESULTS.md`).
