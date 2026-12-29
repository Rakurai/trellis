import { Alert, Box, Button, Typography } from "@mui/material";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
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
  const [confirmed, setConfirmed] = useState(false);
  const what = "branch" in subject ? `branch ${subject.branch}` : `exploration ${subject.exploration}`;
  const send = useMutation({
    mutationFn: async () => {
      const body = "branch" in subject ? { branch: subject.branch } : { exploration: subject.exploration };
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
      {send.isError && <Alert severity="error">{send.error.message}</Alert>}
      <Box sx={{ display: "flex", gap: 1 }}>
        {confirmed ? (
          <Button size="small" variant="contained" color="error" disabled={send.isPending} onClick={() => send.mutate()}>Yes, discard permanently</Button>
        ) : (
          <Button size="small" variant="outlined" color="error" onClick={() => setConfirmed(true)}>Discard</Button>
        )}
        <Button size="small" color="inherit" onClick={onClose}>Cancel</Button>
      </Box>
    </Box>
  );
}
