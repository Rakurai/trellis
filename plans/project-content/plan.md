# Studio project content

[Outcome](../../docs/stories/project-content/story.md) · through `c7fbb21` on `feature/project-content/main`

1. [Accepted #271](https://github.com/Rakurai/trellis/pull/275) · **Send project text and attach a reference by purpose.** Verify the conversation, replay and unchanged reference binding. Reconcile guidance and examples with the same behavior.
2. [Accepted #276](https://github.com/Rakurai/trellis/pull/282) · **Inspect project details.** Use the first slice’s project operations to retrieve complete workflow and evaluation information and request images when needed. Verify exact values through the SDK tool boundary.
3. [Accepted #283](https://github.com/Rakurai/trellis/pull/286) · **Download one retained Studio image.** Use the browser’s native download and the stored output identity. Keep the original bytes including embedded workflow information. Verify that inspection and saving leave the project unchanged.
4. [Accepted #287](https://github.com/Rakurai/trellis/pull/289) · **Preserve missing output checks.** Keep the distinction between a missing checks record and a recorded empty list through the agent read. Verify it alongside existing entries.

The detail and download outcomes share the attempt and output boundary. Finish the detail reads first to reuse file access checks. Neither requires a producer release.
