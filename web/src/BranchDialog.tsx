import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, TextField, Typography } from "@mui/material";
import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { type BranchKind, proposedName, useBranching } from "./branching";
import { branchLabel, short } from "./queries";

const copy: Record<BranchKind, { title: string; button: string; note: (sha: string, parent: string) => string }> = {
  branch: {
    title: "Branch from here",
    button: "Make branch",
    note: (sha, parent) => `Starts a branch at card ${short(sha)}. It shares ${branchLabel(parent)}'s conversation up to that card.`,
  },
  explore: {
    title: "Explore from here",
    button: "Make branch",
    note: (sha, parent) => `Starts a branch at card ${short(sha)} and puts a starting message in its composer for you to edit and send. It shares ${branchLabel(parent)}'s conversation up to that card.`,
  },
  integrate: {
    title: "Integrate into Main",
    button: "Start integration",
    note: (sha) => `Starts a branch from Main that brings card ${short(sha)} into it. You approve the result before Main changes.`,
  },
};

/** The name of a new branch, proposed and editable, and the studio's own words when it refuses it. */
export function BranchDialog({ kind, sha, parent, onClose }: { kind: BranchKind; sha: string; parent: string; onClose: () => void }) {
  const branching = useBranching();
  const [name, setName] = useState(() => proposedName(kind, sha));
  const make = useMutation({
    mutationFn: () => (kind === "integrate" ? branching.integrate(name.trim(), sha) : branching[kind](name.trim(), sha, parent)),
    onSuccess: onClose,
  });
  const text = copy[kind];
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (name.trim() && !make.isPending) make.mutate();
  };
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="xs" component="form" onSubmit={submit}>
      <DialogTitle>{text.title}</DialogTitle>
      <DialogContent sx={{ display: "flex", flexDirection: "column", gap: 2 }}>
        <Typography sx={{ fontSize: 13.5 }}>{text.note(sha, parent)}</Typography>
        <TextField autoFocus size="small" label="Branch name" value={name} onChange={(event) => setName(event.target.value)} />
        {make.isError && <Alert severity="error">{make.error.message}</Alert>}
      </DialogContent>
      <DialogActions>
        <Button color="inherit" onClick={onClose}>Cancel</Button>
        <Button type="submit" variant="contained" disabled={!name.trim() || make.isPending}>{text.button}</Button>
      </DialogActions>
    </Dialog>
  );
}
