# Slice plan: Download an iteration's workflow

Branch `feature/download-workflow/main`. Source `docs/stories/download-workflow/story.md`.

| # | Slice | State |
|---|---|---|
| 1 | A card with an `artifact` offers a labelled download of the file as Optimus wrote it, named for its iteration, with a hint on how to open it and a reason line for a missing, unreadable or directory artifact. | delivered in [PR 424](https://github.com/Rakurai/trellis/pull/424), issue [#422](https://github.com/Rakurai/trellis/issues/422) |

One slice carries the whole feature. Writing into ComfyUI's library stays out.

The real-browser check (story criterion 6) passed after the feature PR opened: Chromium against an isolated ComfyUI 0.47.0 with frontend 1.61.13 saved a representative 47-node workflow byte for byte under the expected name, and dropping it opened a new tab that left the previous workflow and the original artifact unchanged. No render and no live ComfyUI. Evidence is on [PR 426](https://github.com/Rakurai/trellis/pull/426#issuecomment-8163308351).
