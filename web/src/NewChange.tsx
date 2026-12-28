import { Alert, Box, Button, CircularProgress, Typography } from "@mui/material";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useApi } from "./api/ApiContext";
import { draftFromForm } from "./ChangeDraft";
import { branchesKey, cardsKey, ensureOk, useReadChangeForm } from "./queries";
import { quiet } from "./theme";

/**
 * The way to start a change without the Studio agent: it reads Optimus's form for the branch and stores a draft from
 * the form's defaults, which the card then shows to edit. Nothing runs until the operator runs the draft.
 */
export function NewChange({ branch, busy }: { branch: string; busy: string | null }) {
  const api = useApi();
  const queries = useQueryClient();
  const readForm = useReadChangeForm(branch);
  const start = useMutation({
    mutationFn: async () => {
      const body = draftFromForm(await readForm());
      ensureOk(await api.PUT("/api/project/branches/{branch}/card", { params: { path: { branch } }, body }), "The studio did not start the change.");
    },
    onSettled: () => Promise.all([queries.invalidateQueries({ queryKey: cardsKey(branch) }), queries.invalidateQueries({ queryKey: branchesKey })]),
  });
  return (
    <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, flexWrap: "wrap" }}>
      <Button
        variant="contained"
        disabled={start.isPending || busy !== null}
        startIcon={start.isPending ? <CircularProgress size={14} color="inherit" /> : undefined}
        onClick={() => start.mutate()}
      >
        New change
      </Button>
      {busy !== null && <Typography sx={quiet}>{`Optimus is running on ${busy}; a new change can start when it finishes.`}</Typography>}
      {start.isError && <Alert severity="error">{start.error.message}</Alert>}
    </Box>
  );
}
