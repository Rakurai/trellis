import { Alert, Box, Button, MenuItem, TextField, Typography } from "@mui/material";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useApi } from "./api/ApiContext";
import { branchesKey, cardsKey, ensureOk, unwrap, type ExplorationDocument, type IterationDocument } from "./queries";

type Action = "branch" | "run" | "apply";
type Defaults = Record<string, unknown>;

const labels: Record<Action, string> = { branch: "Branch from here", run: "Generate more", apply: "Apply" };

/** The operations Optimus offers on one card, exactly as offered; each opens Optimus's own defaults before anything is sent. */
export function CardActions({ item }: { item: IterationDocument | ExplorationDocument }) {
  const [open, setOpen] = useState<Action | null>(null);
  const offered = (item.actions as string[]).filter((action): action is Action => action === "branch" || action === "run" || action === "apply");
  if (offered.length === 0) return null;
  return (
    <Box sx={{ mt: 1.5, display: "flex", flexDirection: "column", gap: 1 }}>
      <Box sx={{ display: "flex", flexWrap: "wrap", gap: 1 }}>
        {offered.map((action) => (
          <Button key={action} size="small" variant={open === action ? "contained" : "outlined"} onClick={() => setOpen(open === action ? null : action)}>
            {labels[action]}
          </Button>
        ))}
      </Box>
      {open && <ActionForm key={open} action={open} item={item} onClose={() => setOpen(null)} />}
    </Box>
  );
}

function ActionForm({ action, item, onClose }: { action: Action; item: IterationDocument | ExplorationDocument; onClose: () => void }) {
  const api = useApi();
  const branch = useParams()["*"] ?? "";
  const iterationId = "tries" in item ? undefined : item.id;
  const explorationId = "tries" in item ? item.id : undefined;
  const [defaults, setDefaults] = useState<Defaults | null | undefined>(undefined);
  const [loadFailure, setLoadFailure] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [name, setName] = useState("");
  const [count, setCount] = useState("1");
  const [chosen, setChosen] = useState("");

  const load = async () => {
    setLoading(true);
    setLoadFailure(null);
    try {
      const query = { action, ...(iterationId ? { iteration: iterationId } : {}), ...(explorationId ? { exploration: explorationId } : {}) };
      const result = await api.GET("/api/project/form" as never, { params: { query } } as never);
      const form = unwrap(result as { data?: Defaults; error?: unknown }, "The studio did not give the defaults for this action.");
      setDefaults(form);
      if (typeof form.name === "string") setName(form.name);
      if (typeof form.count === "number") setCount(String(form.count));
    } catch (error) {
      setLoadFailure(error instanceof Error ? error.message : "The studio did not give the defaults for this action.");
    } finally {
      setLoading(false);
    }
  };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => void load(), [loadFailure === null]);

  const queries = useQueryClient();
  const navigate = useNavigate();
  const choices = "choices" in item ? item.choices : [];
  const amount = Number(count);
  const valid = action === "branch" ? name.trim() !== "" : action === "run" ? Number.isInteger(amount) && amount >= 1 : chosen !== "";
  const send = useMutation({
    mutationFn: async () => {
      const path = { path: { branch } };
      const post = api.POST as unknown as (url: string, init: unknown) => Promise<{ error?: unknown }>;
      if (action === "branch") ensureOk(await post("/api/project/branches/{branch}/branch", { params: path, body: { iteration: iterationId, name: name.trim() } }), "The studio did not make the branch.");
      if (action === "run") ensureOk(await post("/api/project/branches/{branch}/run", { params: path, body: { iteration: iterationId, count: amount } }), "The studio did not start more runs.");
      if (action === "apply") ensureOk(await post("/api/project/branches/{branch}/apply", { params: path, body: { exploration: explorationId, iteration: chosen } }), "The studio did not apply the choice.");
    },
    onSuccess: async () => {
      await Promise.all([queries.invalidateQueries({ queryKey: cardsKey(branch) }), queries.invalidateQueries({ queryKey: branchesKey })]);
      onClose();
      if (action === "branch") void navigate(`/branch/${name.trim()}`);
    },
  });

  if (loadFailure) {
    return (
      <Alert severity="error" action={<Button color="inherit" size="small" onClick={() => setLoadFailure(null)}>Retry</Button>}>
        {loadFailure}
      </Alert>
    );
  }
  if (defaults === undefined) return <Typography sx={{ fontSize: 13, color: "text.secondary" }}>Loading…</Typography>;

  return (
    <Box component="form" aria-label={labels[action]} onSubmit={(event) => { event.preventDefault(); if (valid) send.mutate(); }} sx={{ display: "flex", flexDirection: "column", gap: 1.5, maxWidth: 420 }}>
      {action === "branch" && <TextField size="small" label="New branch name" value={name} onChange={(event) => setName(event.target.value)} />}
      {action === "run" && <TextField size="small" type="number" label="How many more samples" value={count} onChange={(event) => setCount(event.target.value)} slotProps={{ htmlInput: { min: 1, step: 1 } }} />}
      {action === "apply" && (
        <TextField select size="small" label="Result to keep" value={chosen} onChange={(event) => setChosen(event.target.value)}>
          {choices.map((choice) => (
            <MenuItem key={choice} value={choice}>{choice}</MenuItem>
          ))}
        </TextField>
      )}
      {send.isError && <Alert severity="error">{send.error.message}</Alert>}
      <Box sx={{ display: "flex", gap: 1 }}>
        <Button type="submit" size="small" variant="contained" disabled={!valid || send.isPending}>
          {labels[action]}
        </Button>
        <Button size="small" color="inherit" onClick={onClose}>Cancel</Button>
      </Box>
    </Box>
  );
}
