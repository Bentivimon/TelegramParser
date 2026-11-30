# Synthetic data

`generate.py` produces data shaped like what this project collects from
Telegram (`ChannelUserName`/`PostId`/`CommentId`/`CommentDate`/
`CommentText`/`SenderId`/`Country`), but every value is fabricated:
template sentences (uk/ru/en, plus some empty "media-only" rows) combined
with a seeded random number generator, fake channel names
(`demo_newsfeed`, `demo_community`, `demo_discussion`), fake numeric
sender ids. **No real channel names, usernames, or scraped comment text
appear anywhere in this file or its output** - safe to run, inspect, and
publish, per checklist §6 (only synthetic or de-identified/aggregated
data belongs in the public repo - see `SECURITY.md`).

Usage:

```bash
python sandbox/synthetic_data/generate.py 20   # prints 20 JSON rows to stdout
```

or from Python:

```python
from generate import generate_synthetic_comment_dicts
rows = generate_synthetic_comment_dicts(n=100, seed=42)
```

The same `(n, seed)` pair always produces the exact same dataset - this
matters for `sandbox/demo_pipeline/run_demo.py` and
`sandbox/tutorials/README.md` to be reproducible. Each row also carries an
`expected_language` field (NOT part of the real `Comments` schema) - the
known ground truth for that template sentence, used by the demo as a
sanity check against `language_id.detect_language()`.

Tested in `tests/test_sandbox.py` (determinism, row count, fake-channel
containment, valid `Country`/`expected_language` values).
