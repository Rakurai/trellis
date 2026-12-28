# Caller fixtures

Copied unchanged from `docs/fixtures/caller/` in `github.com/Rakurai/optimus` (main at
`6c0f8830b791f2d7c8ade443fe39a63f8105bdec`, 2026-12-22), so tests do not depend on a sibling checkout. Optimus's
`docs/caller-contract.md` owns their shape; refresh them from there and do not edit them here.

| File | Shape shown |
| --- | --- |
| `history-cards.json` | A `clo history` result: a setup, a change and an adoption card, oldest first |
| `record-change.json` | The `record` of `clo show` for the change card |
| `record-project-setup.json` | The `record` of `clo show` for the setup card |
| `request-change.json`, `result-change.json`, `validate-result.json` | A `clo change` request, its success document and a `clo validate` result (`valid`, `errors`, `effective`) |
| `rubric.json` | The `rubric` of `clo show --view rubric` |
| `record-optimization-start.json`, `record-optimization-try.json`, `record-abandoned-member.json`, `record-optimization-end.json`, `record-selection.json`, `record-adoption.json` | The records of one exploration, `opt-4`, one record each |
| `optimization-record.json` | The `record` of `clo show opt-4`: hand-assembled, see below |
| `request-evidence.json`, `result-evidence.json` | A `clo evidence` request of two references and its two results (`ok`, with `provisional`) |
| `error-change-abandoned.json`, `error-target-moved.json` | Error documents: category `abandonment` and category `refusal`, each with `guidance` and `last_durable` |

The contract has no fixture for an invalid validate result (tests script one with `script.json` `validate`), the `diff` view, a `NOT_A_RECORD` refusal, a card whose `measurement_status` is
`unscored`, an evidence result whose `outcome` is not `ok`, an error document of category `halt` or `interruption`, or an
evidence refusal. `fake_clo.py` supplies a minimal diff shaped by the contract, and tests derive the others from these
files or write them by hand, as `plans/records-reader/notes.md` records. Documents the fake writes for the commits its
`optimize` makes (`made.json`) are hand-written change records, not Optimus files.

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

## Plugin fixture

`tests/fixtures/plugin/row-kinds.json` is copied unchanged from `docs/fixtures/plugin/row-kinds.json` in
`github.com/Rakurai/optimus` (main at `6c0f8830b791f2d7c8ade443fe39a63f8105bdec`). It is the `schema` of
`clo schema row-kinds`: the plugin's `row_kinds` and `measurements`. `fake_clo.py` answers `clo schema row-kinds` with it.

`tests/fixtures/plugin/description.json` is not an Optimus file. It is the `schema` of `clo schema plugin` as Trellis reads it for the declared inputs: `inputs` holds each input's `name`, `kind` (`file` or `directory`), `destination`, `media_types` and `required`, the members the plugin contract lists under "Domain description". The contract spells no keys for them and no fixture shows the schema answer (an open question the editable-draft notes record), so the keys follow Optimus's typed plugin model (`src/clo/models/plugin.py`) and `reference_image` is the input `request-change.json` names. `fake_clo.py` answers `clo schema plugin` with it. Replace it with Optimus's own document when the contract ships one.

## Iteration fixture

`iteration-more.json` is copied unchanged from `docs/fixtures/caller/` in `github.com/Rakurai/optimus` (main at
`c0a6aad8fee1712be03a9662efe516b693887344`, 2026-12-28): Optimus's worked two-run Iteration for the caller contract in
`docs/caller-contract.md`. `tests/contract_documents.py` builds the other Iteration, Exploration and History documents
from the contract's types (`src/clo/models/caller.py`) and the fake `clo` serves them through its `documents` script.
The earlier fixtures above are the shapes the features not yet moved still read.
