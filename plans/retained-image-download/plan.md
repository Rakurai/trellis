# Download a retained image

Through [project planning](../roadmap.html#s-download) at `c7fbb21` · `feature/retained-image-download/main`

## Authorized · Save one image from a Studio attempt

The browser saves the selected output. Studio verifies the retained file and limits what can leave the project. The [story](../../docs/stories/retained-image-download/story.md) covers safety, unchanged bytes and passive access together. A control without verified bytes or a route without the control would leave the operator unable to complete this action safely.

This uses saved Studio data alone. No Optimus launch, new adapter or workflow export is needed.
