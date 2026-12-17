# Download a retained image

Through [slice #266](https://github.com/Rakurai/trellis/issues/266) · `feature/retained-image-download/main`

## Accepted · Save one image from a Studio attempt

The browser saves a verified retained PNG without changing its bytes or writing to the project. The [story](../../docs/stories/retained-image-download/story.md) limits the action to Studio attempt results. Images with embedded text remain viewable and unavailable for download.

[Server checks](https://github.com/Rakurai/trellis/issues/267) establish which files can leave the project. [Result controls](https://github.com/Rakurai/trellis/issues/268) use that listing. Studio checks file structure because a decoder that displays a picture can accept additional metadata or trailing data. The browser handles the save.

[Independent review](https://github.com/Rakurai/trellis/issues/266#issuecomment-7818753752) verified the saved bytes and unchanged project. [PR #269](https://github.com/Rakurai/trellis/pull/269) integrated the slice into the feature branch at `fdef2b2`.
