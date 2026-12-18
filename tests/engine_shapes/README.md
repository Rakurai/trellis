# Engine record shapes

Source-read, not recorded from a live run: these files were written on 2026-12-15 from comfy-opt's source and tests at its `main` (merge `cfe3c8d`), read without running anything. The routine tests and the substitute engine read them. The first authorized live run replaces them with recorded files, so this directory is their lasting home.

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
