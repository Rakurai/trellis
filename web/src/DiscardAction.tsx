import { Alert, Box, Button, Typography } from "@mui/material";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { useApi } from "./api/ApiContext";
import { branchesKey, cardsKey, ensureOk, unwrap } from "./queries";
import { useUnsentStore } from "./unsent";

type Subject = { branch: string } | { exploration: string; on: string };

/**
 * Discards a branch or an exploration after an explicit confirmation; it cannot be undone. Afterwards the lists are read again, a removed branch's unsent text
 * is dropped, and the view moves to the default branch when it was showing the removed one.
 */
export function DiscardAction({ subject, onClose }: { subject: Subject; onClose: () => void }) {
  const api = useApi();
  const queries = useQueryClient();
  const navigate = useNavigate();
  const unsent = useUnsentStore();
  const viewing = useParams()["*"] ?? "";
  const what = "branch" in subject ? `branch ${subject.branch}` : `exploration ${subject.exploration}`;
  const body = "branch" in subject ? { branch: subject.branch } : { exploration: subject.exploration };
  const form = useQuery({
    queryKey: ["action", "discard", body],
    queryFn: async () => unwrap(await api.GET("/api/project/form", { params: { query: { action: "discard", ...body } } }), "Could not read discard form."),
  });
  const send = useMutation({
    mutationFn: async () => {
      ensureOk(await api.POST("/api/project/discard", { body }), `The studio did not discard ${what}.`);
    },
    onSuccess: async () => {
      if ("branch" in subject) {
        unsent.write(subject.branch, "");
        const listing = await queries.fetchQuery({ queryKey: branchesKey, staleTime: 0, queryFn: async () => unwrap(await api.GET("/api/project/branches"), "The studio did not list the branches.") });
        queries.removeQueries({ queryKey: cardsKey(subject.branch) });
        queries.removeQueries({ queryKey: ["thread", subject.branch] });
        if (viewing === subject.branch) void navigate(`/branch/${encodeURIComponent(listing.default_branch)}`);
      } else {
        await Promise.all([queries.invalidateQueries({ queryKey: cardsKey(subject.on) }), queries.invalidateQueries({ queryKey: branchesKey })]);
      }
      onClose();
    },
  });
  return (
    <Box role="alertdialog" aria-label={`Discard ${what}`} sx={{ display: "flex", flexDirection: "column", gap: 1, maxWidth: 420 }}>
      <Typography sx={{ fontSize: 13 }}>{`Discard ${what}? This removes it from the history and cannot be undone.`}</Typography>
      {form.isError && <Alert severity="error">{form.error.message}</Alert>}
      {send.isError && <Alert severity="error">{send.error.message}</Alert>}
      <Box sx={{ display: "flex", gap: 1 }}>
        <Button size="small" variant="contained" color="error" disabled={!form.isSuccess || send.isPending} onClick={() => send.mutate()}>Yes, discard permanently</Button>
        <Button size="small" color="inherit" onClick={onClose}>Cancel</Button>
      </Box>
    </Box>
  );
}
