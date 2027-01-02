import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, Typography } from "@mui/material";
import { useState } from "react";
import { type StudioProps, type Tab, upload as storeFile } from "./studio";
import { quiet } from "./theme";
import { type WorkflowChoice, WorkflowPicker } from "./WorkflowPicker";

const errorText = (error: unknown) => (error instanceof Error ? error.message : "Trellis could not import the workflow.");

/** Import an existing workflow by a picked or typed server path, or by uploading it. Nothing starts until the draft is approved. */
export function ImportDialog({
  project,
  tab,
  act,
  onClose,
}: Pick<StudioProps, "act"> & { project: string | undefined; tab: Tab; onClose: () => void }) {
  const [choice, setChoice] = useState<WorkflowChoice>({ path: "" });
  const [working, setWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const prepare = async (file: WorkflowChoice) => {
    setWorking(true);
    setError(null);
    try {
      await act("prepare", { tab: tab.id, path: file.path, ...(file.version === undefined ? {} : { version: file.version }) });
      onClose();
    } catch (failure) {
      setError(errorText(failure));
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
      <DialogTitle>Import a workflow</DialogTitle>
      <DialogContent sx={{ display: "flex", flexDirection: "column", gap: 2, pt: "8px !important" }}>
        <Typography sx={quiet}>Prepares a draft for review. Nothing runs until you approve it.</Typography>
        <WorkflowPicker
          choice={choice}
          onChoose={(next) => {
            setError(null);
            setChoice(next);
          }}
          disabled={working}
        />
        <Button component="label" variant="outlined" disabled={working} sx={{ alignSelf: "flex-start" }}>
          Upload a file instead
          <input
            hidden
            type="file"
            accept=".json,application/json"
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = "";
              if (file) void upload(file);
            }}
          />
        </Button>
        {error && <Alert severity="error">{error}</Alert>}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={working}>
          Cancel
        </Button>
        <Button
          variant="contained"
          disabled={working || path === ""}
          onClick={() => void prepare({ ...choice, path })}
        >
          Prepare import
        </Button>
      </DialogActions>
    </Dialog>
  );
}
