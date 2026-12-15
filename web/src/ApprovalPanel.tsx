import { Alert, Box, Button, Link, Typography } from "@mui/material";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link as RouterLink } from "react-router-dom";
import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";
import { type AttemptView, attemptKey, runConfigKey, useAttempt } from "./attempts";

const panelSx = { m: 3, p: 2, border: "1px solid #23262C", borderRadius: "10px", bgcolor: "#131519" } as const;

/** The run config card on the Integration location: what would run, why it cannot, and the single approval. */
export function ApprovalPanel() {
  const api = useApi();
  const queries = useQueryClient();
  const [approved, setApproved] = useState<string | null>(null);

  const runConfig = useQuery({
    queryKey: runConfigKey,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/project/run-config");
      if (error?.error.kind === "run_config_missing") return null;
      if (error || !data) throw new Error(failureMessage(error, "The run config did not load."));
      return data;
    },
  });

  const approve = useMutation({
    mutationFn: async (version: string) => {
      const { data, error } = await api.POST("/api/project/approvals", { body: { version } });
      if (error || !data) throw new Error(failureMessage(error, "The approval was not accepted."));
      return data;
    },
    onSuccess: (attempt) => {
      queries.setQueryData(attemptKey(attempt.attempt_id), attempt);
      setApproved(attempt.attempt_id);
      void queries.invalidateQueries({ queryKey: runConfigKey });
    },
  });

  const attemptId = approved ?? runConfig.data?.attempt_id ?? null;
  const attempt = useAttempt(attemptId);

  if (runConfig.isPending) return null;
  if (runConfig.isError) {
    return (
      <Alert severity="error" sx={{ m: 3 }}>
        {runConfig.error.message}
      </Alert>
    );
  }
  const view = runConfig.data;
  if (view === null) return null;

  return (
    <Box component="section" aria-label="Run config" sx={panelSx}>
      <Typography component="h2" sx={{ fontSize: 14, fontWeight: 600, mb: 1 }}>
        Run config
      </Typography>
      {view.render_count !== null && (
        <Typography sx={{ fontSize: 13, mb: 1 }}>
          {view.render_count} {view.render_count === 1 ? "render" : "renders"}
        </Typography>
      )}
      {view.problems.length > 0 && (
        <Box component="ul" sx={{ m: 0, mb: 1, pl: 2.5 }}>
          {view.problems.map((problem) => (
            <Typography component="li" key={`${problem.kind}:${problem.message}`} sx={{ fontSize: 13 }}>
              {problem.message}
            </Typography>
          ))}
        </Box>
      )}
      {approve.isError && (
        <Alert severity="error" sx={{ mb: 1 }}>
          {approve.error.message}
        </Alert>
      )}
      {attemptId !== null ? (
        <AttemptSummary attempt={attempt.data} attemptId={attemptId} />
      ) : (
        view.can_approve && (
          <Button variant="contained" disabled={approve.isPending} onClick={() => approve.mutate(view.version)}>
            Approve and go
          </Button>
        )
      )}
    </Box>
  );
}

function AttemptSummary({ attempt, attemptId }: { attempt: AttemptView | undefined; attemptId: string }) {
  return (
    <Box sx={{ display: "flex", alignItems: "center", gap: 2 }}>
      {attempt?.state === "running" && <Typography sx={{ fontSize: 13 }}>Running</Typography>}
      {attempt?.state === "interrupted" && <Typography sx={{ fontSize: 13 }}>Interrupted</Typography>}
      {attempt?.progress && (
        <Typography sx={{ fontSize: 13 }}>
          {attempt.progress.completed} of {attempt.progress.total} outputs
        </Typography>
      )}
      <Link component={RouterLink} to={attempt?.link ?? `/results/${attemptId}`}>
        Open result
      </Link>
    </Box>
  );
}
