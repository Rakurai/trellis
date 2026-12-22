# Caller fixtures

Copied unchanged from `docs/fixtures/caller/` in `github.com/Rakurai/optimus` (main at
`6c0f8830b791f2d7c8ade443fe39a63f8105bdec`, 2026-12-22), so tests do not depend on a sibling checkout. Optimus's
`docs/caller-contract.md` owns their shape; refresh them from there and do not edit them here.

| File | Shape shown |
| --- | --- |
| `history-cards.json` | A `clo history` result: a setup, a change and an adoption card, oldest first |
| `record-change.json` | The `record` of `clo show` for the change card |
| `record-project-setup.json` | The `record` of `clo show` for the setup card |
| `rubric.json` | The `rubric` of `clo show --view rubric` |
| `record-optimization-start.json`, `record-optimization-try.json`, `record-abandoned-member.json`, `record-optimization-end.json`, `record-selection.json`, `record-adoption.json` | The records of one exploration, `opt-4`, one record each |
| `optimization-record.json` | The `record` of `clo show opt-4`: hand-assembled, see below |

The contract has no fixture for the `diff` view, a `NOT_A_RECORD` refusal or a card whose `measurement_status` is
`unscored`. `fake_clo.py` supplies a minimal diff shaped by the contract, and tests derive the others from these files
or write them by hand, as `plans/records-reader/notes.md` records.

`optimization-record.json` is not an Optimus file. Optimus's fixtures hold single records, so this document was
assembled by hand from the six exploration records above, following the "Optimization record" table of the contract:
`optimization_id`, `state` (`applied`), `target`, `reserves_target`, `found_via` (`branch`), `start`, `members`, `end`,
`selection` and `adoption`, with `members` in `ordinal` order. The records are unchanged except for one member: the
contract's fixtures give the `end` record two completed members and one abandoned, but only one completed try
(`try-7`, ordinal 3) and the abandoned `try-6` (ordinal 2), so `try-5` (ordinal 1, commit `9fb1d3e…`, the parent of
the abandoned member) was written by hand from `record-optimization-try.json` with its own identity, request,
intervention, summaries and lesson. `candidates` is absent because the exploration is applied. Tests derive the
unfinished, unapplied, branch-gone and unreadable variants from it in code. Replace it with Optimus's own
document when the contract ships one.
