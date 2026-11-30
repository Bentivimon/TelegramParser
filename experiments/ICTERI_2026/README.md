# ICTERI 2026

**Status: this file describes existing code in this repo as Stage 2
groundwork (checklist "ТЗ · Sandbox"). Which specific service below maps
to the ICTERI paper (if either) is unconfirmed - TODO, see
`experiments/ACIT_2026/README.md` for the same caveat on that side. Do
not cite this README as the paper's own description without checking
against the actual manuscript.**

## What already exists: `TelegramParser.Detection`

A FastAPI service (`detection-app`, port 8020) building a coordinated-
comment-behaviour ("dyad") detector directly against the `Comments`
table, exposed via `POST /analyze` and `GET /results`:

- **Dyad construction** (`build_dyads()`): pairs of comments posted
  within a short time window of each other (`max_window_sec`), scored by
  text similarity (`pairwise_cosine_sparse()` over TF-IDF vectors) plus
  heuristic features (`upper_ratio()`, timing stats via
  `compute_prev_window_stats()`).
- **Weak labelling**: since no ground-truth "coordinated/not coordinated"
  label exists, candidate positives are derived from clustering/similarity
  thresholds rather than manual annotation (see the "weak_label" column
  and the comments around `target_pos_rate`/`POOL_TOP_N` in
  `run_analysis()`) - an explicit, documented limitation of this
  approach, not an unstated one.
- **Classifier benchmark**: a grouped train/test split that keeps both
  classes represented (`group_split_with_both_classes()`, using
  `sklearn.model_selection.GroupShuffleSplit` grouped by channel so the
  same channel doesn't leak between train and test) evaluating several
  classical models (logistic regression, linear/quadratic discriminant
  analysis, naive Bayes, k-NN, decision tree, SVM) on AUC, average
  precision, precision/recall-at-k, and inference latency p95
  (`benchmark_latency_p95()`) - this is the kind of benchmark
  methodology `docs/requirements.md`'s acceptance-test table (П1-П3) asks
  this project to apply formally to its *own* Stage 1 criteria, already
  present here for a different (Stage 2) task.

## What this is NOT (yet)

- Weak-labelled, not a certified detector - no claim is made anywhere in
  this repo that its output identifies real coordinated inauthentic
  behaviour; it is research groundwork.
- Not wired into this checklist's newer provenance/audit/search layers.
- Not covered by this repo's `tests/`.
- Not confirmed as "the ICTERI paper" specifically - see the status note
  above.
