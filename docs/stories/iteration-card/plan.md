# Slice plan: One card for each iteration

Branch `feature/iteration-card/main`. Source `docs/stories/iteration-card/story.md`.

| # | Slice | State |
|---|---|---|
| 1 | Cards, exploration groups, samples, files and answers, and additional runs read from the new Iteration and Exploration documents against the fake `clo`. The loopback file route restricted to `output_dir` and `artifact`. The agent's read tools moved to the same reader. The earlier shapes and the evidence call deleted. | merged (PR #409, issue #401, tasks #402 to #407) |
| 2 | Corrective slice for the review of PR #410: complete iteration detail, each run's own state, pending answers without "not asked", an applied exploration that keeps its record, image load failure versus missing, the cause when Approve cannot read history, SVG sandboxed, and the Unreadable machinery removed (story criteria 10 to 17). | merged (PR #419, issue #411, tasks #412 to #418) |

Slice design kept it whole. Independent review of `a3fa1ce..5c3d64e` found two defects (a NUL-byte path, inherited cards counted for Approve), fixed at `8fa3fa9` and confirmed. Whole-feature review of `7ac811d..a697881` found the feature supported. Its limitations are in `notes.md`, with the contract gaps, kept beside this plan.

Slice 2 was commissioned after the whole-feature review of PR #410 found the first delivery lost detail the PRD requires. Its review of `2473eb1..64ba652` found no blocking defect, and `64ba652..863cc0d` was confirmed. Its deferrals are in `notes.md`.
