# Laboratory examples

Worked examples for `education/methodological_guide.md`'s exercise list.

## Worked example: exercise 3 (swapping non-adjacent rows in the audit chain)

Exercise 3 asks: deliberately break the chain differently than
`tests/test_audit.py`'s existing tests do (which only test one tampered
field, one deleted row, and one adjacent-pair swap), predict the
violations, then check. Here is that worked through with a
5-row chain, swapping the 1st and 4th rows (non-adjacent) rather than two
neighbours:

```python
rows = build_chain(5)                 # Ids 1,2,3,4,5 in a valid chain
rows[0], rows[3] = rows[3], rows[0]   # list order becomes Id 4,2,3,1,5
violations = audit_log.verify_chain_rows(rows)
```

Actual output (this was run, not predicted-then-assumed):

```
row_id=4 reason='prev_hash mismatch'
row_id=2 reason='prev_hash mismatch'
row_id=1 reason='prev_hash mismatch'
row_id=5 reason='prev_hash mismatch'
Total violations: 4
```

Why 4, not 2: `verify_chain_rows()` walks the list *in the order given*,
tracking one `expected_prev` as it goes - it has no notion of "the real
Id order," only "the order I was handed." So as soon as the first
out-of-place row is hit, every row after it in that list is checked
against the wrong `expected_prev`, and keeps failing until the list ends
(row 3 here happens to still pass by coincidence of this particular
swap's values - verify this yourself with a different swap and dataset
size; it is not true in general). The practical lesson: `verify_chain_rows`
assumes its caller provides rows ordered by `Id` ascending (see its
docstring) - `AuditLogRepository.verify_chain()` does this via `ORDER BY
AuditLogEntry.Id.asc()`. Feeding it rows in a different order isn't a
"row got reordered in storage" scenario (Postgres rows have no inherent
order - the repository always asks for one explicitly), it is closer to
a caller bug, and this exercise is really about noticing that
distinction.

## Adding another worked example

Follow the same shape: state the exercise, show the exact code run, show
the exact (not paraphrased) output, then explain *why*, referencing the
specific module/function involved.
