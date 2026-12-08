# Test standards

These standards govern test design, validation surfaces and evidence in Trellis. The project's red-then-green slice workflow, role assignments and merge gates are owned by the shared PoC workflow; a green routine suite is the baseline for merging a slice.

## What earns a test

Judge a test by the invariant it protects, the consequence of its failing, a credible way the code could regress, and what already protects it. Later contributors copy the nearest test, including a weak oracle or needless mocking, so keep the examples worth copying. When a module is deepened, re-examine its tests at the new interface rather than carrying their old structure forward.

Specify expected results independently of the implementation. A commit-trailer parser is tested against trailer text written out by hand from the documented format, not against text produced by Trellis's own writer, since a round trip hides symmetrical mistakes. Assert observable behavior: the state Trellis reports, the command it issues, the exit status it returns.

## Test boundaries

Substitute at the seam where Trellis meets a sibling tool or ComfyUI, and nowhere else.

- **`clo` and `comfy-opt`:** use small fake executables on `PATH` that print canned output and exit with canned codes. Trellis then runs its real subprocess code, including timeout and exit-status handling.
- **ComfyUI:** use a fake HTTP server for lifecycle and health. Cover unreachable, slow and unhealthy responses as well as the healthy case.
- **Git:** use a real repository in a temporary directory. Git is a local dependency and the claim is about its behavior, such as branches, commits and trailers.
- **Pure policy** such as halt classification or winner selection is tested through plain function calls with visible inputs.

Fakes can drift from the real tools. Contract tests marked `smoke` that run the real `clo` and `comfy-opt` are the guard against that drift; a fake's canned output should be copied from real output captured by the integration-contract spike.

## Smoke tests

A test needing a real LLM endpoint, a live ComfyUI, a GPU, or the real `clo` and `comfy-opt` executables carries the `smoke` marker. Smoke tests are excluded from the routine run and are executed only when the engineer authorizes that specific run, because they consume time and model budget. Do not skip, quarantine or loosen a failing test to make a run green. Diagnose it across code, expectation and environment, and if the expectation was wrong, say why and how the requirement stays protected.

## Validation and evidence

The routine commands are `uv run ruff check`, `uv run mypy` and `uv run pytest -m "not smoke"`. Automatic formatting is not part of validation. Report which ran and which did not. Distinguish a missing behavior from a missing interface or an unavailable environment, and say what evidence was unavailable, for example that no smoke run was authorized. An empty test directory passing is not evidence of coverage.
