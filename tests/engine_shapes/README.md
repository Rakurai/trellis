# Engine record shapes

These examples support routine tests and the substitute engine. They began as source and test examples from comfy-opt at `cfe3c8d` on 2026-12-15 and have since been updated. They are synthetic fixtures. A separately authorized live run establishes what happened on that run.

Sources, all in the comfy-opt repository:

- Records: `src/comfy_opt/core/run_record.py` (`RunStatus`, `ResultsManifest`, `OutputResult`, `EvaluatorInfo`).
- Run directory layout and atomic writes: `src/comfy_opt/core/run_files.py`.
- Goal spec and bindings: `src/comfy_opt/core/goal.py` (every axis needs a `description`) and `src/comfy_opt/core/bindings.py`.
- Import output: `src/comfy_opt/importer.py`. Standalone evaluation: `tests/test_adapter_standalone.py` and `tests/smoke/test_live_standalone_evaluation.py`.

Files:

- `status.running.json`, `status.complete.json`, `status.failed-unreachable.json`: `status.json`. The engine writes no progress count while running.
- `manifest.complete-scored-stub.json`: a one-output run scored by the placeholder scorer (`evaluator.kind` is `stub`, every axis 0.0).
- `manifest.complete-unjudged-pipeline.json`: a pipeline run with no analyst configured, as the producer serializes it: the one output is `evaluator_failed_with_image` with a whole-output `missing_evidence` entry whose `target` is `null`, and the digest is a placeholder a test replaces with its image's.
- `manifest.failed-submit-rejected.json`: a run ComfyUI rejected at submit. Every slot is `missing`, and the process still exits 0.
- `goal.yaml`, `bindings.yaml`: what Trellis writes into the per-attempt target. Trellis writes them as JSON, which is valid YAML.
- `import.stdout.json`, `evaluate.stdout.json`: the stdout of `comfy-opt import` and `clo evaluate -o json`.

Facts that are not in a file: an unreachable ComfyUI at the probe writes `failed` status and no manifest, and exits non-zero. A local fault writes `failed` status and no manifest. A killed process leaves `running` status forever. comfy-opt sets `failed` on a fault before it writes the manifest.

## Installed Optimus read commands

`clo.runs.json`, `clo.history.json` and `clo.show.json` are the stdout of `clo runs -d PROJECT -o json`, `clo history --run RUN -d PROJECT -o json` and `clo show EXP --run RUN -d PROJECT -o json` from the installed CLI, run on a disposable project and kept path-free. The commit ids are those of that disposable project, so `tests/recorded_support.py` replaces them with the commits of the repository a test builds and adjusts the other fields. These files are the only statement of the read contract in the tests: no test types a record by hand, and no code outside the stand-in `tests/fake_clo.py` produces one.

Facts the examples do not show and the tests therefore assume, to be confirmed against the installed CLI: how a remote-tracking run appears in `runs`, a run with no measured baseline (`baseline: null`), an unknown eligibility (`eligible: null`), a missing measure (`null` in a metric map or `primary_after`), an absent narrative (`""`), an absent measured parent (`null`) and the failure of a command on a repository with no recorded runs (non-zero exit).
