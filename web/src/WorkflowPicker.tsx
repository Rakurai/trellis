import { DescriptionOutlined, FolderOutlined } from "@mui/icons-material";
import { Alert, Box, Button, CircularProgress, List, ListItem, ListItemButton, ListItemText, TextField, Typography } from "@mui/material";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { listWorkflows } from "./studio";
import { mono, quiet } from "./theme";

/** A workflow file on the server: its absolute path and, for a browsed file, the version the listing showed. */
export type WorkflowChoice = { path: string; version?: string };

/** The file name without its folders or .json extension, or "" when the path names no JSON file. */
export function workflowStem(path: string): string {
  const name = path.trim().split("/").pop() ?? "";
  return /\.json$/i.test(name) ? name.replace(/\.json$/i, "") : "";
}

/** Type a server path, or browse the workflow folders and pick a JSON file. Typing drops a browsed file's version. */
export function WorkflowPicker({
  choice,
  onChoose,
  disabled,
}: {
  choice: WorkflowChoice;
  onChoose: (choice: WorkflowChoice) => void;
  disabled: boolean;
}) {
  const [browsing, setBrowsing] = useState(false);
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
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
        <Button size="small" color="inherit" onClick={() => setBrowsing((open) => !open)} aria-expanded={browsing}>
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
        <Button size="small" disabled={parent === null} onClick={() => parent !== null && setPath(parent)}>
          Up
        </Button>
        <Typography sx={{ ...quiet, ...mono, flex: 1, overflowWrap: "anywhere" }}>{here}</Typography>
      </Box>
      <List dense aria-label={`Workflows in ${here}`} sx={{ maxHeight: 220, overflow: "auto", py: 0 }}>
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
                selected={entry.path === selected}
                disabled={disabled}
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
