# Intake evidence

## What reading established

- The [current adapter pin](https://github.com/Rakurai/comfy-opt/blob/b370096/pyproject.toml) uses Optimus `3e068cc`. At that revision [history](https://github.com/Rakurai/optimus/blob/3e068cc/src/clo/cli/history_cmd.py#L21-L35) lists the latest run. Selecting an older thread requires explicit ref resolution. Do not switch the source checkout or silently read the newest run.
- At the pin, [Git operations](https://github.com/Rakurai/optimus/blob/3e068cc/src/clo/core/git_ops.py#L160-L219) identify a run ref and write experiment trailers including the optional output subpath. The [run loop](https://github.com/Rakurai/optimus/blob/3e068cc/src/clo/core/run_loop.py#L296-L300) uses the repository’s `clo/output` directory, with the [run and experiment subpath](https://github.com/Rakurai/optimus/blob/3e068cc/src/clo/core/run_loop.py#L453-L532). [The adapter](https://github.com/Rakurai/comfy-opt/blob/b370096/src/comfy_opt/adapter.py#L179-L197) claims the supplied iteration directory. Standalone evaluations follow a different path. A trailer is a locator, never permission to read an arbitrary path.
- The [SDK feature](https://github.com/Rakurai/optimus/blob/8ca3ecd/plans/sdk-native-loop/spec.md) describes named reads and richer evidence. Verify the installed version before relying on them. Neither feasibility nor automatic best selection establishes which result the operator wants.
- [Standalone live evidence](https://github.com/Rakurai/comfy-opt/pull/96#issuecomment-7793844445) proves four scored images. A replay on Trellis `13188a4` returned an interruption. On a separate one-image fixture, changing only the evaluator label from stub to pipeline was enough to make the report unrecognized. Keep these regressions independent of replica support.

## Verification still needed

No suitable retained multi-run target was found in the sampled local scratch projects. Start with offline real Git records created through the pinned CLI and a scripted adapter if needed. Confirm whether both selected commits retain media and how actual output identities map to the manifest. Missing or ambiguous evidence must remain visible as a limitation. Keep any private sample outside Git. No live call or producer change is authorized by intake.
