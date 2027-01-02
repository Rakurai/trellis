import { DescriptionOutlined, FolderOutlined } from "@mui/icons-material";
import { Alert, Box, Button, CircularProgress, List, ListItem, ListItemButton, ListItemText, TextField, Typography } from "@mui/material";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { fieldsOf, listWorkflows } from "./studio";
import { mono, quiet } from "./theme";

/** A workflow file on the server: its absolute path and, for a browsed file, the version the listing showed. */
export type WorkflowChoice = { path: string; version?: string };

/** The file name without its folders or .json extension, or "" when the path names no JSON file. */
export function workflowStem(path: string): string {
  const name = path.trim().split("/").pop() ?? "";
  return /\.json$/i.test(name) ? name.replace(/\.json$/i, "") : "";
}

/**
 * Track a refusal of a stale browsed version. `refused(error)` returns true when the error was that refusal:
 * the workflow listings are refetched and the picker asks for a new selection. The caller clears its own choice.
 */
export function useStaleWorkflow() {
  const client = useQueryClient();
  const [stale, setStale] = useState(false);
  return {
    stale,
    clear: () => setStale(false),
    refused: (error: unknown) => {
      if (!fieldsOf(error).some(entry => entry.field === "workflow.version")) return false;
      setStale(true);
      void client.invalidateQueries({ queryKey: ["workflows"] });
      return true;
    },
  };
}

/** A quiet button that reads a file from this machine. */
export function UploadButton({
  children,
  disabled,
  onFile,
}: {
  children: ReactNode;
  disabled: boolean;
  onFile: (file: File) => void;
}) {
  return (
    <Button component="label" size="small" color="inherit" disabled={disabled} sx={{ alignSelf: "flex-start" }}>
      {children}
      <input
        hidden
        disabled={disabled}
        type="file"
        accept=".json,application/json"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file) onFile(file);
        }}
      />
    </Button>
  );
}

/** Type a server path, or browse the workflow folders and pick a JSON file. Typing drops a browsed file's version. */
export function WorkflowPicker({
  choice,
  onChoose,
  disabled,
  stale = false,
}: {
  choice: WorkflowChoice;
  onChoose: (choice: WorkflowChoice) => void;
  disabled: boolean;
  /** The chosen file changed after it was listed: show the fresh list and ask for a new selection. */
  stale?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const browsing = open || stale;
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
      {stale && (
        <Alert severity="warning">That workflow changed or is unavailable. Choose it again from the refreshed list.</Alert>
      )}
      <TextField
        label="Workflow path"
        value={choice.path}
        onChange={(event) => onChoose({ path: event.target.value })}
        disabled={disabled}
        size="small"
        fullWidth
        slotProps={{ htmlInput: { spellCheck: false } }}
      />
      <Box>
        <Button size="small" color="inherit" disabled={stale} onClick={() => setOpen(!open)} aria-expanded={browsing}>
          {browsing ? "Hide workflows" : "Browse workflows"}
        </Button>
      </Box>
      {browsing && <WorkflowBrowser selected={choice.path} disabled={disabled} onChoose={onChoose} />}
    </Box>
  );
}

function WorkflowBrowser({
  selected,
  disabled,
  onChoose,
}: {
  selected: string;
  disabled: boolean;
  onChoose: (choice: WorkflowChoice) => void;
}) {
  const [path, setPath] = useState("");
  const listing = useQuery({ queryKey: ["workflows", path], queryFn: ({ signal }) => listWorkflows(path, signal) });
  if (listing.isPending) return <CircularProgress size={18} aria-label="Loading workflows" />;
  if (listing.isError) {
    return (
      <Alert
        severity="error"
        action={
          <Button color="inherit" size="small" onClick={() => path ? setPath("") : void listing.refetch()}>
            {path ? "Browse workflow root" : "Try again"}
          </Button>
        }
      >
        {listing.error.message}
      </Alert>
    );
  }
  const { path: here, parent, entries } = listing.data;
  return (
    <Box sx={{ border: 1, borderColor: "divider", borderRadius: 1 }}>
      <Box sx={{ display: "flex", alignItems: "center", gap: 1, p: 1 }}>
        <Button size="small" color="inherit" disabled={parent === null} onClick={() => parent !== null && setPath(parent)}>
          Up
        </Button>
        <Typography sx={{ ...quiet, ...mono, flex: 1, overflowWrap: "anywhere" }}>{here}</Typography>
      </Box>
      <List dense aria-label={`Workflows in ${here}`} sx={{ maxHeight: "min(220px, 30vh)", overflow: "auto", py: 0 }}>
        {entries.length === 0 && (
          <ListItem>
            <ListItemText secondary="No workflow files or folders here." />
          </ListItem>
        )}
        {entries.map((entry) => (
          <ListItem key={entry.path} disablePadding>
            {entry.directory ? (
              <ListItemButton aria-label={`Open folder ${entry.name}`} onClick={() => setPath(entry.path)}>
                <FolderOutlined fontSize="small" sx={{ mr: 1 }} />
                <ListItemText primary={entry.name} />
              </ListItemButton>
            ) : (
              <ListItemButton
                aria-label={entry.name}
                aria-pressed={entry.path === selected}
                selected={entry.path === selected}
                disabled={disabled || listing.isFetching}
                onClick={() => onChoose({ path: entry.path, ...(entry.version === null ? {} : { version: entry.version }) })}
              >
                <DescriptionOutlined fontSize="small" sx={{ mr: 1 }} />
                <ListItemText primary={entry.name} />
              </ListItemButton>
            )}
          </ListItem>
        ))}
      </List>
    </Box>
  );
}
