import { Alert, Box, Button, MenuItem, TextField, Typography } from "@mui/material";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useApi } from "./api/ApiContext";
import { DiscardAction } from "./DiscardAction";
import { IntegrationStart } from "./IntegrationStart";
import { branchesKey, cardsKey, ensureOk, unwrap, type ExplorationDocument, type IterationDocument } from "./queries";

type Action = "branch" | "run" | "apply" | "discard";

const labels: Record<Action, string> = { branch: "Branch from here", run: "Generate more", apply: "Apply", discard: "Discard" };

/** The operations Optimus offers on one card, exactly as offered; each opens Optimus's own defaults before anything is sent. */
export function CardActions({ item }: { item: IterationDocument | ExplorationDocument }) {
  const [open, setOpen] = useState<Action | null>(null);
  const offered = item.actions.filter((action): action is Action => action === "branch" || action === "run" || action === "apply" || action === "discard");
  const integrate = item.actions.includes("integrate");
  if (offered.length === 0 && !integrate) return null;
  return (
    <Box sx={{ mt: 1.5, display: "flex", flexDirection: "column", gap: 1 }}>
      <Box sx={{ display: "flex", flexWrap: "wrap", gap: 1 }}>
        {offered.map((action) => (
          <Button key={action} size="small" variant={open === action ? "contained" : "outlined"} onClick={() => setOpen(open === action ? null : action)}>
            {labels[action]}
          </Button>
        ))}
      </Box>
      {integrate && <IntegrationStart branch={item.branch} source={item.id} />}
      {open === "discard" && item.kind === "exploration" && <DiscardAction subject={{ exploration: item.id, on: item.branch }} onClose={() => setOpen(null)} />}
      {open && open !== "discard" && offered.includes(open) && <ActionForm key={open} action={open} item={item} onClose={() => setOpen(null)} />}
    </Box>
  );
}

function ActionForm({ action, item, onClose }: { action: Exclude<Action, "discard">; item: IterationDocument | ExplorationDocument; onClose: () => void }) {
  const api = useApi();
  const branch = useParams()["*"] ?? "";
  const context = item.kind === "exploration" ? { exploration: item.id } : { iteration: item.id };
  const form = useQuery({
    queryKey: ["action", action, item.id],
    queryFn: async () => unwrap(await api.GET("/api/project/form", { params: { query: { action, ...context } } }), "Could not read form defaults."),
  });
  const defaults = form.data?.defaults as Record<string, unknown> | undefined;
  const [enteredName, setName] = useState<string>();
  const [enteredCount, setCount] = useState<string>();
  const name = enteredName ?? String(defaults?.name || `branch-${item.id}`);
  const count = enteredCount ?? String(defaults?.count ?? 1);
  const [chosen, setChosen] = useState("");

  const queries = useQueryClient();
  const navigate = useNavigate();
  const choices = item.kind === "exploration" ? item.choices : [];
  const amount = Number(count);
  const valid = action === "branch" ? name.trim() !== "" : action === "run" ? Number.isInteger(amount) && amount >= 1 : chosen !== "";
  const send = useMutation({
    mutationFn: async () => {
      const path = { path: { branch } };
      if (action === "branch") ensureOk(await api.POST("/api/project/branches/{branch}/branch", { params: path, body: { iteration: item.id, name: name.trim() } }), "The studio did not make the branch.");
      if (action === "run") ensureOk(await api.POST("/api/project/branches/{branch}/run", { params: path, body: { iteration: item.id, count: amount } }), "The studio did not start more runs.");
      if (action === "apply") ensureOk(await api.POST("/api/project/branches/{branch}/apply", { params: path, body: { exploration: item.id, iteration: chosen } }), "The studio did not apply the choice.");
    },
    onSuccess: async () => {
      await Promise.all([queries.invalidateQueries({ queryKey: cardsKey(branch) }), queries.invalidateQueries({ queryKey: branchesKey })]);
      onClose();
      if (action === "branch") void navigate(`/branch/${encodeURIComponent(name.trim())}`);
    },
  });

  if (form.isError) {
    return (
      <Alert severity="error" action={<Button color="inherit" size="small" onClick={() => void form.refetch()}>Retry</Button>}>
        {form.error.message}
      </Alert>
    );
  }
  if (form.isPending) return <Typography sx={{ fontSize: 13, color: "text.secondary" }}>Loading…</Typography>;

  return (
    <Box component="form" aria-label={labels[action]} onSubmit={(event) => { event.preventDefault(); if (valid && !send.isPending) send.mutate(); }} sx={{ display: "flex", flexDirection: "column", gap: 1.5, maxWidth: 420 }}>
      {action === "branch" && <TextField size="small" label="New branch name" value={name} onChange={(event) => setName(event.target.value)} />}
      {action === "run" && <TextField size="small" type="number" label="How many more samples" value={count} onChange={(event) => setCount(event.target.value)} slotProps={{ htmlInput: { min: 1, step: 1 } }} />}
      {action === "apply" && (
        <TextField select size="small" label="Result to keep" value={chosen} onChange={(event) => setChosen(event.target.value)}>
          {choices.map((choice) => (
            <MenuItem key={choice} value={choice}>{choice}{item.kind === "exploration" && (choice === item.start ? " · Starting workflow" : " · " + (item.tries.find((trial) => trial.id === choice)?.request ?? "Try"))}</MenuItem>
          ))}
        </TextField>
      )}
      {send.isError && <Alert severity="error">{send.error.message}</Alert>}
      <Box sx={{ display: "flex", gap: 1 }}>
        <Button type="submit" size="small" variant="contained" disabled={!valid || send.isPending}>
          {action === "branch" ? "Create branch" : action === "run" ? "Generate" : "Apply choice"}
        </Button>
        <Button size="small" color="inherit" onClick={onClose}>Cancel</Button>
      </Box>
    </Box>
  );
}
