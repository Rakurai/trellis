import { Alert, Box, Button, Chip, Stack, Typography } from "@mui/material";
import { useState } from "react";
import type { StudioProps } from "./studio";

const preview = (path: string) => `/api/file?path=${encodeURIComponent(path)}`;

/** Saved editable workspaces: where to open them in ComfyUI, their previews, and how to prepare or forget them. */
export function Workspaces({ state, act }: StudioProps) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const workspaces = state.workspaces ?? [];
  const url= typeof state.project?.settings?.comfyui_url==="string"?state.project.settings.comfyui_url: "http://127.0.0.1:8188";

  const run = async (key: string, action: "prepare"|"remove_workspace", args: {workspace:string;tab?:string|null;path?:string}) => {
    setBusy(key);
    setError(null);
    try {
      if(action==="remove_workspace") await act(action,{workspace:args.workspace});
      else if(args.tab&&args.path) await act(action,{tab:args.tab,path:args.path,workspace:args.workspace});
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setBusy(null);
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
                  <a href={url} target="_blank" rel="noreferrer">
                    ComfyUI
                  </a>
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
              <Stack direction="row" spacing={1} sx={{ mt: 1, overflowX: "auto" }}>
                {previews.map((file) => (
                  <Box key={file} sx={{ flex: "none", textAlign: "center" }}>
                    <Box component="img" src={preview(file)} alt={String(file).split("/").pop()} loading="lazy" sx={{ height: 96, borderRadius: 0.5, display: "block" }} />
                    <Button
                      size="small"
                      disabled={busy !== null || !state.active}
                      onClick={() => run(`${id}:${file}`, "prepare", { tab: state.active, workspace: id, path: file })}
                    >
                      Prepare
                    </Button>
                  </Box>
                ))}
              </Stack>
            )}
            <Stack direction="row" spacing={1} sx={{ mt: 1 }}>
              <Button
                variant="outlined"
                size="small"
                disabled={busy !== null || !available || !state.active}
                onClick={() => run(`${id}:workflow`, "prepare", { tab: state.active, workspace: id, path })}
              >
                Prepare workflow
              </Button>
              <Button size="small" color="inherit" disabled={busy !== null} onClick={() => run(`${id}:remove`, "remove_workspace", { workspace: id })}>
                Forget
              </Button>
            </Stack>
          </Box>
        );
      })}
    </Stack>
  );
}
