import { Alert, Box, Button, CircularProgress, Typography } from "@mui/material";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useApi } from "./api/ApiContext";
import { draftFromForm } from "./draftForm";
import { branchesKey, cardsKey, ensureOk, type FormAction, useReadChangeForm } from "./queries";
import { quiet } from "./theme";

const OFFERED: { action: FormAction; label: string; failure: string }[] = [
  { action: "change", label: "New change", failure: "The studio did not start the change." },
  { action: "explore", label: "Explore", failure: "The studio did not start the exploration." },
];

/**
 * The way to start a change or an exploration without the Studio agent: it reads Optimus's form for the action and
 * stores a draft from the form's defaults, which the card then shows to edit. Nothing runs until the operator submits it.
 * Only the actions Optimus lists for the branch are offered.
 */
export function NewChange({ branch, busy, actions }: { branch: string; busy: string | null; actions: string[] }) {
  const api = useApi();
  const queries = useQueryClient();
  const readForm = useReadChangeForm(branch);
  const start = useMutation({
    mutationFn: async (action: FormAction) => {
      const body = draftFromForm(await readForm(action), action);
      ensureOk(
        await api.PUT("/api/project/branches/{branch}/card", { params: { path: { branch } }, body }),
        OFFERED.find((each) => each.action === action)?.failure ?? "The studio did not start the draft.",
      );
    },
    onSettled: () => Promise.all([queries.invalidateQueries({ queryKey: cardsKey(branch) }), queries.invalidateQueries({ queryKey: branchesKey })]),
  });
  return (
    <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, flexWrap: "wrap" }}>
      {OFFERED.filter((each) => actions.includes(each.action)).map((each) => (
        <Button
          key={each.action}
          variant={each.action === "change" ? "contained" : "outlined"}
          color={each.action === "change" ? "primary" : "inherit"}
          disabled={start.isPending || busy !== null}
          startIcon={start.isPending && start.variables === each.action ? <CircularProgress size={14} color="inherit" /> : undefined}
          onClick={() => start.mutate(each.action)}
        >
          {each.label}
        </Button>
      ))}
      {busy !== null && <Typography sx={quiet}>{`Optimus is running on ${busy}; a new draft can start when it finishes.`}</Typography>}
      {start.isError && <Alert severity="error">{start.error.message}</Alert>}
    </Box>
  );
}
