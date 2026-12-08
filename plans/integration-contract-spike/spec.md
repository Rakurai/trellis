# Integration-contract spike, part A (optimus)

Source: feature 1 of `docs/roadmap.md`, approved in project planning on 2026-12-08. There is no Jira story. Feature branch `feature/integration-contract-spike/main`, cut from `main` at `105fefd`.

## Purpose

Find out what `clo` actually does at its process and file boundary, so Trellis's lifecycle and supervision feature is built on observed behavior and its fake tools on real captures. Part B (the real `comfy-opt` CLI and a live ComfyUI) is a separate later feature.

## Scope

Run the following against optimus's `examples/invoice-extractor` target, copied into a temporary git repository. Do not change `../optimus`.

- `clo` help and version behavior, and the environment's adapter discovery.
- `scaffold-check`, `status`, `history` and `show` on a fresh target.
- `optimize` pointed at an unreachable endpoint, to capture a halt without LLM spend.
- SIGINT and SIGTERM during that run, and what resume does afterward.
- Two `optimize` runs on one repository.
- Whether each command runs without prompts.

No real LLM calls. A real capped chain is a separate follow-up that the engineer authorizes and runs.

## Questions to answer

Each answer is recorded as observed, derived (from optimus's own tests) or not available.

1. Which commands emit machine-readable output, and in what shape?
2. How does a halt appear: exit code, stderr, git state, output files?
3. Can `optimize` start and resume with no prompts?
4. What do stop and resume do mid-iteration, and do optimus issues #53 and #54 cover it?
5. Does `clo` expose a version, and where does the output directory live?
6. What happens when two `optimize` runs target one repository?
7. Can `clo` report which adapters it sees?

## Acceptance criteria

- `spike-results/optimus-contract.md` answers all seven questions and labels each answer's evidence.
- Captured output is saved under `spike-results/fixtures/` with the command that produced it. Derived fixtures are labeled "derived, not observed".
- Each optimus row in the ledger in `docs/roadmap.md` is updated to file, already covered or drop, with the evidence cited. No request is filed.
- No Trellis source code changes and no changes to `../optimus` or `../comfy-opt`.

## Constraints

- No LLM calls, no spend, and no ComfyUI.
- Fixtures contain no credentials or machine-specific secrets.
- Fake-tool executables are built in the lifecycle feature, not here.
