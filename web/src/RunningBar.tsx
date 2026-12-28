import { Alert, Box, Button, Typography } from "@mui/material";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useApi } from "./api/ApiContext";
import { useElapsed } from "./OpenCard";
import { branchesKey, cardsKey, ensureOk } from "./queries";

/** The top of a card whose work is under way: how long it has run and, when Optimus lists it, the way to stop it. */
export function RunningBar({ branch, startedAt, canStop }: { branch: string; startedAt: string; canStop: boolean }) {
  const api = useApi();
  const queries = useQueryClient();
  const elapsed = useElapsed(startedAt);
  const stop = useMutation({
    mutationFn: async () => ensureOk(await api.POST("/api/project/branches/{branch}/card/stop", { params: { path: { branch } } }), "The studio did not stop the run."),
    onSettled: () => Promise.all([queries.invalidateQueries({ queryKey: cardsKey(branch) }), queries.invalidateQueries({ queryKey: branchesKey })]),
  });
  return (
    <Box role="status" sx={{ display: "flex", alignItems: "center", gap: 2, mb: 1.5, flexWrap: "wrap" }}>
      <Typography sx={{ fontSize: 14, fontWeight: 600, color: "warning.main" }}>{`Working, ${elapsed}`}</Typography>
      {canStop && (
        <Button size="small" variant="outlined" color="inherit" disabled={stop.isPending || stop.isSuccess} onClick={() => stop.mutate()} sx={{ ml: "auto" }}>
          {stop.isSuccess ? "Stopping" : "Stop"}
        </Button>
      )}
      {stop.isError && <Alert severity="error" sx={{ width: "100%" }}>{stop.error.message}</Alert>}
    </Box>
  );
}
