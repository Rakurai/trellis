import { Alert, Box, Button, Chip, Link, Stack, Typography } from "@mui/material";
import { useState } from "react";
import { workspacePictures } from "./pictureData";
import { PictureRow } from "./RunEvidence";
import type { StudioProps } from "./studio";

/** Saved editable workspaces: where to open them in ComfyUI, their previews, and how to prepare or forget them. */
export function Workspaces({ state, act, busy }: StudioProps) {
  const [error, setError] = useState<string | null>(null);
  const workspaces = state.workspaces ?? [];
  const url= typeof state.project?.settings?.comfyui_url==="string"?state.project.settings.comfyui_url: "http://127.0.0.1:8188";

  const run = async (action: "prepare"|"remove_workspace", args: {workspace:string;tab?:string|null;path?:string}) => {
    setError(null);
    try {
      if(action==="remove_workspace") await act(action,{workspace:args.workspace});
      else if(args.tab&&args.path) await act(action,{tab:args.tab,path:args.path,workspace:args.workspace});
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    }
  };

  if (workspaces.length === 0) return <Typography color="text.secondary">No workspaces yet.</Typography>;
  return (
    <Stack spacing={2} aria-label="Workspaces">
      {error && <Alert severity="error">{error}</Alert>}
      {workspaces.map((workspace) => {
        const id: string = workspace.id;
        const path: string = workspace.path;
        const previews: string[] = workspace.previews ?? [];
        const limitations: string[] = workspace.limitations ?? [];
        const available: boolean = workspace.available;
        const name = String(path).split("/").pop() ?? path;
        return (
          <Box key={id} component="section" aria-label={`Workspace ${id}`} sx={{ border: 1, borderColor: "divider", borderRadius: 1, p: 2 }}>
            <Stack direction="row" spacing={1} sx={{ alignItems: "center", flexWrap: "wrap" }}>
              <Typography sx={{ fontWeight: 700 }}>{id}</Typography>
              {workspace.parent && <Chip size="small" label={`from ${workspace.parent}`} />}
              {!available && <Chip size="small" color="warning" label="Workflow file missing" />}
            </Stack>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
              {url ? (
                <>
                  Open{" "}
                  <Link href={url} target="_blank" rel="noreferrer">
                    ComfyUI
                  </Link>
                  , then Workflows → Trellis → {name}. Save images with its Save node to see previews here.
                </>
              ) : (
                <>Open ComfyUI, then Workflows → Trellis → {name}.</>
              )}
            </Typography>
            {limitations.map((limitation) => (
              <Alert key={limitation} severity="info" sx={{ mt: 1 }}>
                {limitation}
              </Alert>
            ))}
            {previews.length > 0 && (
              <Box sx={{ mt: 1 }}>
                <PictureRow
                  pictures={workspacePictures(workspace)}
                  label={`Previews of ${id}`}
                  after={(picture) => (
                    <Button
                      size="small"
                      disabled={busy || !state.active}
                      onClick={() => run("prepare", { tab: state.active, workspace: id, path: picture.path })}
                    >
                      Prepare
                    </Button>
                  )}
                />
              </Box>
            )}
            <Stack direction="row" spacing={1} sx={{ mt: 1 }}>
              <Button
                variant="outlined"
                size="small"
                disabled={busy || !available || !state.active}
                onClick={() => run("prepare", { tab: state.active, workspace: id, path })}
              >
                Prepare workflow
              </Button>
              <Button size="small" color="inherit" disabled={busy} onClick={() => run("remove_workspace", { workspace: id })}>
                Forget
              </Button>
            </Stack>
          </Box>
        );
      })}
    </Stack>
  );
}
