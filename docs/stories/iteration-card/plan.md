# Slice plan: One card for each iteration

Branch `feature/iteration-card/main`. Source `docs/stories/iteration-card/story.md`.

| # | Slice | State |
|---|---|---|
| 1 | Cards, exploration groups, samples, files and answers, and additional runs read from the new Iteration and Exploration documents against the fake `clo`. The loopback file route restricted to `output_dir` and `artifact`. The agent's read tools moved to the same reader. The earlier shapes and the evidence call deleted. | merged (PR #409, issue #401, tasks #402 to #407) |

Slice design kept it whole. Independent review of `a3fa1ce..5c3d64e` found two defects (a NUL-byte path, inherited cards counted for Approve), fixed at `8fa3fa9` and confirmed. Whole-feature review of `7ac811d..a697881` found the feature supported. Its limitations are in `notes.md`, with the contract gaps, kept beside this plan.
