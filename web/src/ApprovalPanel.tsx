import { Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle, Link, Typography } from "@mui/material";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link as RouterLink } from "react-router-dom";
import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";
import { type AttemptRef, type AttemptView, attemptKey, runConfigKey, useAttempt } from "./attempts";

const panelSx = { m: 3, p: 2, border: "1px solid #23262C", borderRadius: "10px", bgcolor: "#131519" } as const;

/** The run config card on the Integration location: what would run, why it cannot, and the single approval. */
export function ApprovalPanel({ displayed }: { displayed: string | null }) {
  const api = useApi();
  const queries = useQueryClient();
  const [approved, setApproved] = useState<{ attemptId: string; version: string } | null>(null);
  const [confirming, setConfirming] = useState<{ kind: "approve"; version: string } | { kind: "run-again"; version: string; attemptId: string } | null>(null);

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
      const { data, error } = await api.POST("/api/project/approvals", { body: { version, confirmed_real_render: true } });
      if (error || !data) throw new Error(failureMessage(error, "The approval was not accepted."));
      return data;
    },
    onSuccess: (attempt) => {
      queries.setQueryData(attemptKey(attempt.attempt_id), attempt);
      setApproved({ attemptId: attempt.attempt_id, version: attempt.run_config_version });
      void queries.invalidateQueries({ queryKey: runConfigKey });
    },
  });

  const runAgain = useMutation({
    mutationFn: async (fromAttempt: string) => {
      const { data, error } = await api.POST("/api/project/attempts/{attempt_id}/run-again", {
        params: { path: { attempt_id: fromAttempt } },
        body: { confirmed_real_render: true },
      });
      if (error || !data) throw new Error(failureMessage(error, "Run again was not accepted."));
      return data;
    },
    onSuccess: (attempt) => {
      queries.setQueryData(attemptKey(attempt.attempt_id), attempt);
      setApproved({ attemptId: attempt.attempt_id, version: attempt.run_config_version });
      void queries.invalidateQueries({ queryKey: runConfigKey });
    },
  });

  // The card describes the newest stored version. An attempt submitted for another version is not this card's attempt.
  const current = runConfig.data?.version === displayed ? runConfig.data : null;
  // A just-submitted attempt shows at once, until the server's list includes it; from then on the server names the latest attempt.
  const submitted =
    current !== null && approved?.version === current.version && !current.attempts.some((each) => each.attempt_id === approved.attemptId)
      ? approved.attemptId
      : null;
  const attemptId = current === null ? null : (submitted ?? current.attempt_id);
  const attempt = useAttempt(attemptId);

  // When the shown attempt stops running, the server's answer about Run again and the attempt list may have changed.
  const wasRunning = useRef(false);
  const state = attempt.data?.state;
  useEffect(() => {
    if (state === "running") wasRunning.current = true;
    else if (state !== undefined && wasRunning.current) {
      wasRunning.current = false;
      void queries.invalidateQueries({ queryKey: runConfigKey });
    }
  }, [state, queries]);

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

  // A confirmation belongs to the version or attempt it was opened for and to the action the server still permits for it.
  const stillValid =
    confirming !== null &&
    current !== null &&
    confirming.version === current.version &&
    (confirming.kind === "approve" ? attemptId === null && current.can_approve : confirming.attemptId === attemptId && current.can_run_again);
  if (confirming !== null && !stillValid) setConfirming(null);

  return (
    <Box component="section" aria-label="Run config" sx={panelSx}>
      <Typography component="h2" sx={{ fontSize: 14, fontWeight: 600, mb: 1 }}>
        Run config
      </Typography>
      {current === null ? (
        <Typography sx={{ fontSize: 13 }}>This run config is for another version than the one displayed.</Typography>
      ) : (
        <>
          {current.render_count !== null && (
            <Typography sx={{ fontSize: 13, mb: 1 }}>
              {current.render_count} {current.render_count === 1 ? "render" : "renders"}
            </Typography>
          )}
          {current.problems.length > 0 && (
            <Box component="ul" sx={{ m: 0, mb: 1, pl: 2.5 }}>
              {current.problems.map((problem) => (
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
          {runAgain.isError && (
            <Alert severity="error" sx={{ mb: 1 }}>
              {runAgain.error.message}
            </Alert>
          )}
          {attemptId !== null ? (
            <AttemptSummary
              attempt={attempt.data}
              attemptId={attemptId}
              attempts={current.attempts}
              canRunAgain={current.can_run_again}
              running={runAgain.isPending}
              onRunAgain={() => setConfirming({ kind: "run-again", version: current.version, attemptId })}
            />
          ) : (
            current.can_approve && (
              <Button variant="contained" disabled={approve.isPending} onClick={() => setConfirming({ kind: "approve", version: current.version })}>
                Approve and go
              </Button>
            )
          )}
        </>
      )}
      <RealRenderConfirmation
        open={stillValid}
        onCancel={() => setConfirming(null)}
        onConfirm={() => {
          if (!stillValid || approve.isPending || runAgain.isPending) return;
          if (confirming.kind === "approve") approve.mutate(confirming.version);
          else runAgain.mutate(confirming.attemptId);
          setConfirming(null);
        }}
      />
    </Box>
  );
}

interface RealRenderConfirmationProps {
  open: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}

function RealRenderConfirmation({ open, onCancel, onConfirm }: RealRenderConfirmationProps) {
  return (
    <Dialog open={open} onClose={onCancel} aria-labelledby="real-render-title" transitionDuration={0}>
      <DialogTitle id="real-render-title">Start a real render?</DialogTitle>
      <DialogContent>
        <DialogContentText>This run makes one real render through comfy-opt and ComfyUI.</DialogContentText>
      </DialogContent>
      <DialogActions>
        <Button onClick={onCancel}>Cancel</Button>
        <Button variant="contained" onClick={onConfirm}>
          Start the render
        </Button>
      </DialogActions>
    </Dialog>
  );
}

interface AttemptSummaryProps {
  attempt: AttemptView | undefined;
  attemptId: string;
  attempts: AttemptRef[];
  canRunAgain: boolean;
  running: boolean;
  onRunAgain: () => void;
}

function AttemptSummary({ attempt, attemptId, attempts, canRunAgain, running, onRunAgain }: AttemptSummaryProps) {
  // The shown attempt can be one the run config list has not caught up with yet; it still has its own link.
  const listed = attempts.some((each) => each.attempt_id === attemptId)
    ? attempts
    : [...attempts, { attempt_id: attemptId, link: attempt?.link ?? `/results/${attemptId}` }];
  return (
    <Box>
      <Box sx={{ display: "flex", alignItems: "center", gap: 2 }}>
        {attempt?.state === "running" && <Typography sx={{ fontSize: 13 }}>Running</Typography>}
        {attempt?.state === "interrupted" && <Typography sx={{ fontSize: 13 }}>Interrupted</Typography>}
        {attempt?.state === "complete" && attempt.failed && <Typography sx={{ fontSize: 13 }}>Failed</Typography>}
        {listed.length === 1 && (
          <Link component={RouterLink} to={attempt?.link ?? listed[0]?.link ?? `/results/${attemptId}`}>
            Open result
          </Link>
        )}
        {canRunAgain && (
          <Button variant="contained" disabled={running} onClick={onRunAgain}>
            Run again
          </Button>
        )}
      </Box>
      {listed.length > 1 && (
        <Box component="ul" sx={{ m: 0, mt: 1, pl: 2.5 }}>
          {listed.map((each, index) => (
            <Typography component="li" key={each.attempt_id} sx={{ fontSize: 13 }}>
              {index === listed.length - 1 ? `Attempt ${index + 1} (latest)` : `Attempt ${index + 1}`}{" "}
              <Link component={RouterLink} to={each.link}>
                {`Open result of attempt ${index + 1}`}
              </Link>
            </Typography>
          ))}
        </Box>
      )}
    </Box>
  );
}
