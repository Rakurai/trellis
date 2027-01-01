import { Alert, Box, Button, Chip, Link, Stack, Typography } from "@mui/material";
import { useState } from "react";
import { mediaKind, workspacePictures } from "./pictureData";
import { PictureRow } from "./RunEvidence";
import { fieldsOf, type Schema, type StudioProps, type Tab } from "./studio";
import { changeLabel } from "./TabSidebar";
import { mono, quiet } from "./theme";

type Copy = Schema["Workspace"];

/** Where a review of this copy lands, mirroring the service's rule: only an untouched branch still at the copy's basis continues. */
function destination(copy: Copy, target: Tab | undefined): string | null {
  if (!copy.parent) return null;
  const last = target?.entries?.at(-1);
  const searching = last !== undefined && "search" in last && !last.adopted && !last.dismissed;
  if (target && target.tip === copy.parent && !target.draft && !target.pending && !searching) return null;
  const reason = !target
    ? "no branch holds this copy"
    : target.tip !== copy.parent
      ? `${target.title} has moved on`
      : searching
        ? `${target.title} has a search in progress`
        : `${target.title} already has work in progress`;
  return `Review opens a new branch from the original basis (${reason}). ${target?.title ?? "The current branch"} is left unchanged.`;
}

/** Editable copies of this branch (or, with `all`, every active copy and legacy unowned ones): how to open them, their previews, and how to review them. */
export function Workspaces({ state, act, busy, all = false }: StudioProps & { all?: boolean }) {
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [opening, setOpening] = useState<string[]>([]);
  const active = state.active;
  // A published copy is retired: its material is reached from the published change.
  const copies = state.workspaces.filter(
    (copy) => !copy.published && (all || (active !== null && copy.tab === active)),
  );
  const url =
    state.comfyui?.url ??
    (typeof state.project?.settings?.comfyui_url === "string" ? state.project.settings.comfyui_url : null);
  const tabs = [...state.tabs, ...(state.archived ?? [])];

  const run = async (id: string, request: () => Promise<void>, hold = false) => {
    if (hold && opening.includes(id)) return;
    setErrors((current) => Object.fromEntries(Object.entries(current).filter(([key]) => key !== id)));
    if (hold) setOpening((current) => [...current, id]);
    try {
      await request();
    } catch (caught) {
      const fields = fieldsOf(caught);
      setErrors((current) => ({ ...current, [id]: fields.map((item) => item.message).join(" ") }));
    } finally {
      if (hold) setOpening((current) => current.filter((item) => item !== id));
    }
  };

  if (!copies.length) return all ? <Typography color="text.secondary">No editable copies yet.</Typography> : null;
  return (
    <Stack spacing={2} aria-label="Editable copies">
      {copies.map((copy) => {
        const { id, path } = copy;
        const name = path.split("/").pop() ?? path;
        const parent = state.changes.find((change) => change.id === copy.parent);
        const owner = tabs.find((item) => item.id === copy.tab);
        const target = owner ?? state.tabs.find((item) => item.id === active);
        const notice = destination(copy, target);
        const holder = tabs.find((item) => item.draft?.workspace === id);
        const reviewing = Boolean(holder) || opening.includes(id) || !target;
        const review = (source: string) =>
          target
            ? run(id, () => act("prepare", { tab: target.id, workspace: id, path: source }), true)
            : Promise.resolve();
        return (
          <Box
            key={id}
            component="section"
            aria-label={`Editable copy ${name}`}
            sx={{ border: 1, borderColor: "divider", borderRadius: 1, p: 2 }}
          >
            <Stack direction="row" spacing={1} sx={{ alignItems: "center", flexWrap: "wrap" }}>
              <Typography component="h3" sx={{ fontWeight: 700 }}>
                {name}
              </Typography>
              <Chip
                size="small"
                variant="outlined"
                label={copy.tab ? `Branch ${owner?.title ?? copy.tab}` : "Earlier copy, no branch"}
              />
              {!copy.available && <Chip size="small" color="warning" label="Workflow file missing" />}
              {holder && <Chip size="small" color="info" label={`Under review on ${holder.title}`} />}
            </Stack>
            <Typography variant="body2" sx={{ mt: 1 }}>
              {copy.parent
                ? `Based on ${parent ? changeLabel(parent) : "an earlier change"} · ${copy.parent}`
                : "No parent"}
            </Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
              {url ? (
                <Link href={url} target="_blank" rel="noreferrer">
                  Open ComfyUI
                </Link>
              ) : (
                "Open ComfyUI"
              )}
              {`, then Workflows → Trellis → ${name}. Save files with the workflow’s Save nodes to see previews here.`}
            </Typography>
            <Typography sx={{ ...quiet, ...mono, overflowWrap: "anywhere" }}>{path}</Typography>
            {notice && (
              <Alert severity="info" sx={{ mt: 1 }}>
                {notice}
              </Alert>
            )}
            {copy.limitations?.map((limitation) => (
              <Alert key={limitation} severity="info" sx={{ mt: 1 }}>
                {limitation}
              </Alert>
            ))}
            {errors[id] && <Alert severity="warning" sx={{ mt: 1 }}>{`Review unavailable: ${errors[id]}`}</Alert>}
            {copy.previews && copy.previews.length > 0 && (
              <Box sx={{ mt: 1 }}>
                <PictureRow
                  pictures={workspacePictures(copy)}
                  label={`Previews of ${name}`}
                  after={(picture) => mediaKind(picture.path) === "image" && (
                    <Button size="small" disabled={busy || reviewing} onClick={() => void review(picture.path)}>
                      Review this preview
                    </Button>
                  )}
                />
              </Box>
            )}
            <Stack direction="row" spacing={1} sx={{ mt: 1 }}>
              <Button
                variant="outlined"
                size="small"
                disabled={busy || reviewing || !copy.available}
                onClick={() => void review(path)}
              >
                Review saved workflow
              </Button>
              <Button
                size="small"
                color="inherit"
                disabled={busy || Boolean(holder) || opening.includes(id)}
                onClick={() => void run(id, () => act("remove_workspace", { workspace: id }))}
              >
                Forget
              </Button>
            </Stack>
          </Box>
        );
      })}
    </Stack>
  );
}
