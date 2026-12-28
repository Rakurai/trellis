# Caller fixtures

Copied unchanged from `docs/fixtures/caller/` in `github.com/Rakurai/optimus` (main at
`6c0f8830b791f2d7c8ade443fe39a63f8105bdec`, 2026-12-22), so tests do not depend on a sibling checkout. Optimus's
`docs/caller-contract.md` owns their shape; refresh them from there and do not edit them here.

| File | Shape shown |
| --- | --- |
| `request-change.json`, `result-change.json`, `validate-result.json` | A `clo change` request, its success document and a `clo validate` result (`valid`, `errors`, `effective`) |
| `rubric.json` | The `rubric` of `clo show --view rubric` |
| `error-change-abandoned.json`, `error-target-moved.json` | Error documents: category `abandonment` and category `refusal`, each with `guidance` and `last_durable` |

The contract has no fixture for an invalid validate result (tests script one with `script.json` `validate`), a
`NOT_A_RECORD` refusal, or an error document of category `halt` or `interruption`; tests derive them from these files
or write them by hand. Documents the fake writes for the commits its `optimize` makes (`made.json`) are hand-written
Iterations, not Optimus files.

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
