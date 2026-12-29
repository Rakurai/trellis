import { Alert, Box, Button, MenuItem, TextField, Typography } from "@mui/material";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useApi } from "./api/ApiContext";
import { draftFromForm } from "./draftForm";
import { branchesKey, cardsKey, ensureOk, type HistoryItem, formKey, readForm, unwrap, useBranches } from "./queries";

type Source = { id: string; branch: string; label: string };

/**
 * Starts an integration draft without running it. With `source` (an iteration of `branch`) the operator picks the target
 * branch; without it `branch` is the target and the operator picks a source iteration from the other branches' histories.
 * The draft is stored on the target from Optimus's form for the integration, and the target opens to edit it.
 */
export function IntegrationStart({ branch, source }: { branch: string; source?: string }) {
  const api = useApi();
  const queries = useQueryClient();
  const navigate = useNavigate();
  const branches = useBranches();
  const [shown, setShown] = useState(false);
  const [chosen, setChosen] = useState("");
  const targets = (branches.data?.branches ?? []).filter((each) => each.name !== branch && each.actions.includes("integrate"));

  const sources = useQuery({
    queryKey: ["integration-sources", branch],
    enabled: shown && source === undefined,
    queryFn: async (): Promise<Source[]> => {
      const found: Source[] = [];
      const seen = new Set<string>();
      for (const other of (branches.data?.branches ?? []).filter((each) => each.name !== branch)) {
        let page: number | null = 1;
        while (page !== null) {
          const read: { items: HistoryItem[]; next_page: number | null } = unwrap(
            await api.GET("/api/project/branches/{branch}/history", { params: { path: { branch: other.name }, query: { page } } }),
            `The studio did not read the cards of ${other.name}.`,
          );
          for (const item of read.items) {
            const iterations = item.kind === "exploration" ? item.tries : [item];
            for (const each of iterations) {
              if (each.branch === branch || seen.has(each.id) || !each.actions.includes("integrate")) continue;
              seen.add(each.id);
              found.push({ id: each.id, branch: each.branch, label: `${each.id} · ${each.request ?? "Iteration"}` });
            }
          }
          page = read.next_page;
        }
      }
      return found;
    },
  });

  const prepare = useMutation({
    mutationFn: async () => {
      const target = source === undefined ? branch : chosen;
      const from = source ?? chosen;
      const existing = unwrap(await api.GET("/api/project/branches/{branch}/card", { params: { path: { branch: target } } }), "The studio did not read the open card.");
      if (existing.open) throw new Error(`${target} already has a draft. Submit or discard that draft first.`);
      const form = await queries.fetchQuery({
        queryKey: formKey(target, "integrate", from),
        queryFn: () => readForm(api, target, "integrate", from),
        staleTime: 0,
      });
      ensureOk(await api.PUT("/api/project/branches/{branch}/card", { params: { path: { branch: target } }, body: draftFromForm(form, "integrate", from) }), "The studio did not start the integration draft.");
      return target;
    },
    onSuccess: async (target) => {
      await Promise.all([queries.invalidateQueries({ queryKey: cardsKey(target) }), queries.invalidateQueries({ queryKey: branchesKey })]);
      setShown(false);
      void navigate(`/branch/${encodeURIComponent(target)}`);
    },
  });

  const choices = source === undefined ? (sources.data ?? []).map((each) => ({ value: each.id, text: each.label, group: each.branch })) : targets.map((each) => ({ value: each.name, text: each.name, group: "" }));
  const grouped = [...new Set(choices.map((each) => each.group))];
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
      <Box>
        <Button size="small" variant={shown ? "contained" : "outlined"} color={shown ? "primary" : "inherit"} onClick={() => setShown(!shown)}>
          Integrate
        </Button>
      </Box>
      {shown && (
        <Box component="form" aria-label="Integrate" onSubmit={(event) => { event.preventDefault(); if (chosen !== "" && !prepare.isPending) prepare.mutate(); }} sx={{ display: "flex", flexDirection: "column", gap: 1.5, maxWidth: 420 }}>
          {sources.isError && <Alert severity="error">{sources.error.message}</Alert>}
          {sources.isPending && source === undefined && <Typography sx={{ fontSize: 13, color: "text.secondary" }}>Loading…</Typography>}
          {(source !== undefined || sources.data) && choices.length === 0 && (
            <Typography sx={{ fontSize: 13, color: "text.secondary" }}>{source === undefined ? "No other branch has an iteration to integrate." : "No other branch can receive this iteration."}</Typography>
          )}
          {choices.length > 0 && (
            <TextField select size="small" label={source === undefined ? "Iteration to integrate" : "Target branch"} value={chosen} onChange={(event) => setChosen(event.target.value)}>
              {grouped.flatMap((group) => [
                ...(group ? [<MenuItem key={`group-${group}`} disabled sx={{ opacity: 1, fontWeight: 600 }}>{group}</MenuItem>] : []),
                ...choices.filter((each) => each.group === group).map((each) => <MenuItem key={each.value} value={each.value}>{each.text}</MenuItem>),
              ])}
            </TextField>
          )}
          {prepare.isError && <Alert severity="error">{prepare.error.message}</Alert>}
          <Box sx={{ display: "flex", gap: 1 }}>
            <Button type="submit" size="small" variant="contained" disabled={chosen === "" || prepare.isPending}>Prepare draft</Button>
            <Button size="small" color="inherit" onClick={() => setShown(false)}>Cancel</Button>
          </Box>
        </Box>
      )}
    </Box>
  );
}
