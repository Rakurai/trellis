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

The contract has no fixture for the `diff` view, a `NOT_A_RECORD` refusal or a card whose `measurement_status` is
`unscored`. `fake_clo.py` supplies a minimal diff shaped by the contract, and tests derive the others from these files
or write them by hand, as `plans/records-reader/notes.md` records.
