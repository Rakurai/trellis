# Retained image download

The [approved story](../../docs/stories/retained-image-download/story.md) defines R1–R3 in full. This is the independent Studio image portion of [export results](../../docs/stories/export-results/story.md) selected in the [roadmap](../roadmap.html#s-download). Only the Studio attempt result is in scope.

Use the saved attempt and slot identity. A preview alone cannot prove that a file is safe to export. If safety cannot be established, keep the download unavailable. No provider or external history changes.

Validate offline with local retained fixtures, including safe and rejected neighbors, direct requests, reopen, browser download bytes and absence of side effects. Follow docs/agents/workflow.md for affected backend attempt and result tests, frontend result tests, API checks and independent browser review. No live services or model calls.

Branch `feature/retained-image-download/main` from `c7fbb21b866e5d6d29c22d8618e9338901696c30`. Keep the [slice plan](plan.md) in `docs/stories/retained-image-download/plan.md` at completion.
