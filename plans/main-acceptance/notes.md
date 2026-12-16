# Main acceptance notes

Unresolved reasoning only. Approved requirements live in `spec.md`.

- **Dedicated ref alternative.** Holding revisions on `refs/trellis/main`, as proposals sit on `refs/trellis/proposal/integration`, never touches the checkout and needs no working-tree step. It was set aside because `docs/architecture.md` records accepted revisions in Git branches and later forks and integrations branch from Main. If the checkout sync proves fragile in slice design (for example Git hooks or a checkout that is not on `main`), return here before reversing the decision.
- **Checkout not on `main`.** Opening only requires the marker at `HEAD`, so `HEAD` can be another branch. Then the advance is a plain compare-and-swap of `refs/heads/main` with no working-tree step. Slice design confirms the two paths with real Git.
- **Agent reads of Main.** The trusted-entry story leaves projections of Main revisions to the feature that introduces them. This feature adds no agent tool for Main, which keeps criterion 5 simple. The feature that lets the agent discuss Main owns that projection.
- **Revision number versus commit identity.** The link uses the number, which is stable while Main only appends. If a later feature can rewrite or re-root Main, the link needs the commit identifier too.
- **Same path, new content.** Each revision replaces `workflow.json` and `run-config.json` at the top level, so Main's tip always shows the current accepted workflow and history holds the earlier ones. Later integration may want a different layout. That is its decision.
