# Slice plan: Download an iteration's workflow

Branch `feature/download-workflow/main`. Source `docs/stories/download-workflow/story.md`.

| # | Slice | State |
|---|---|---|
| 1 | A card with an `artifact` offers a labelled download of the file as Optimus wrote it, named for its iteration, with a hint on how to open it and a reason line for a missing, unreadable or directory artifact. | delivered in [PR 424](https://github.com/Rakurai/trellis/pull/424), issue [#422](https://github.com/Rakurai/trellis/issues/422) |

One slice carries the whole feature. Writing into ComfyUI's library stays out.

The real-browser check against ComfyUI (story criterion 6) was not run: no throwaway ComfyUI and no authorization for the live one.
