# ACIT 2026

**Status: this file describes existing code in this repo as Stage 2
groundwork (checklist "ТЗ · Sandbox"). Which specific service below maps
to the ACIT paper (if either) is unconfirmed - TODO, see
`CITATION.cff`/`AUTHORS.md` for the same kind of open item on author
details. Do not cite this README as the paper's own description without
checking against the actual manuscript.**

## What already exists: `TelegramParser.ChannelAudience`

A FastAPI service (`channel-audience-app`, port 8010) doing audience/
cross-channel network analysis directly against the `Comments` table
(`load_data_from_pg()`), exposed via `POST /analyze` (runs in the
background, writes results under `OUTPUT_DIR`) and `GET /results`:

- **Channel overlap metrics** (`channel_overlap_metrics()`) and a
  user-user network projected from shared discussion threads
  (`project_user_user_from_user_thread()`), with Louvain community
  detection (`louvain_communities()`) and betweenness/other centralities
  (`centralities()`).
- **Topic modelling**: TF-IDF features + NMF (`topic_model_nmf_better()`,
  `sklearn.feature_extraction.text.TfidfVectorizer` +
  `sklearn.decomposition.NMF`) - this is the TF-IDF/NMF capability named
  in `docs/requirements.md`'s Z3-LID-NORMALIZATION row; it already exists
  here, just not yet wired to the newer `Comments.NormalizedText`/
  `Language` columns from `sql/migrations/0003_language_normalization.sql`
  (it runs its own tokenization, `tokenize_ua_ru()`, directly over
  `CommentText`).
- **Cross-channel "narrative transfer" detection**
  (`find_transfer_events()`, `best_lag_corr()`): correlates topic-activity
  time series between channels at different time lags to flag a topic
  appearing in one channel shortly before another, plus "bridge user"
  identification (`bridge_users_for_event()`) and a transfer graph
  (networkx `DiGraph`, rendered with matplotlib).

## What this is NOT (yet)

- Not wired into this checklist's newer provenance/audit/search layers
  (`CollectionRuns`, `AuditLog`, `Comments.SearchVector`) - it reads
  `Comments` directly via its own SQLAlchemy engine.
- Not covered by this repo's `tests/` (no automated test exists for this
  service's analysis functions).
- Not confirmed as "the ACIT paper" specifically - see the status note
  above.
