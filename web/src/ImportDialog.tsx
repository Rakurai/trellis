import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, Typography } from "@mui/material";
import { useState } from "react";
import { type StudioProps, type Tab, upload as storeFile } from "./studio";
import { quiet } from "./theme";
import { type WorkflowChoice, WorkflowPicker, UploadButton, useStaleWorkflow } from "./WorkflowPicker";

const errorText = (error: unknown) => (error instanceof Error ? error.message : "Trellis could not import the workflow.");

/**
 * Import an existing workflow by a picked or typed server path, or by uploading it. The file is copied into
 * `target` (the project and branch it lands in); the original is left alone. Nothing starts until the draft is approved.
 */
export function ImportDialog({
  project,
  target,
  tab,
  act,
  onClose,
}: Pick<StudioProps, "act"> & { project: string | undefined; target: string; tab: Tab; onClose: () => void }) {
  const [choice, setChoice] = useState<WorkflowChoice>({ path: "" });
  const [working, setWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const stale = useStaleWorkflow();

  const prepare = async (file: WorkflowChoice) => {
    setWorking(true);
    setError(null);
    try {
      await act("prepare", { tab: tab.id, path: file.path, ...(file.version === undefined ? {} : { version: file.version }) });
      onClose();
    } catch (failure) {
      if (stale.refused(failure)) setChoice({ path: "" });
      else setError(errorText(failure));
    } finally {
      setWorking(false);
    }
  };

  const upload = async (file: File) => {
    setWorking(true);
    setError(null);
    try {
      const stored = await storeFile(file, project);
      await prepare({ path: stored.path });
    } catch (failure) {
      setError(errorText(failure));
      setWorking(false);
    }
  };

  const path = choice.path.trim();
  return (
    <Dialog open onClose={working ? undefined : onClose} fullWidth maxWidth="sm">
      <DialogTitle>Import into {target}</DialogTitle>
      <DialogContent sx={{ display: "flex", flexDirection: "column", gap: 2, pt: "8px !important" }}>
        <Typography sx={quiet}>
          Prepare a draft from a copy of this workflow. Importing leaves the original unchanged and starts no render.
        </Typography>
        <WorkflowPicker
          choice={choice}
          stale={stale.stale}
          onChoose={(next) => {
            setError(null);
            stale.clear();
            setChoice(next);
          }}
          disabled={working}
        />
        <UploadButton disabled={working} onFile={(file) => void upload(file)}>
          Upload a file instead
        </UploadButton>
        {error && <Alert severity="error">{error}</Alert>}
      </DialogContent>
      <DialogActions>
        <Button color="inherit" onClick={onClose} disabled={working}>
          Cancel
        </Button>
        <Button variant="contained" disabled={working || path === ""} onClick={() => void prepare({ ...choice, path })}>
          Prepare draft
        </Button>
      </DialogActions>
    </Dialog>
  );
}
