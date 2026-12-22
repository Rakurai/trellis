# Workspace polish: slice plan

Story: [`story.md`](story.md). The feature spec was retired with the feature branch and lives in its Git history.

| Slice | Outcome | State |
| --- | --- | --- |
| #391 | Panel chevrons in title bars (W1); Send becomes Stop for replies and operations (W2) | Merged, PR #394 |
| #395 | Unscored reason on the card; empty-rubric test (K2) | Merged, PR #397 |

Not covered by a test, noted at the whole-feature review: a failing stop request, a failing branches query while the conversation renders (Send then shows during a run), and a reply and an operation running together (the reply's Stop wins).
