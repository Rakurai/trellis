import { Alert, Box, Button, Typography } from "@mui/material";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { useApi } from "./api/ApiContext";
import { ChangeDraft, type Settle } from "./ChangeDraft";
import { branchesKey, cardsKey, ensureOk, type OpenCard, type Refusal } from "./queries";
import { panel, quiet, sectionLabel } from "./theme";

/** "2 min 14 s", counted in the browser from the time the studio recorded; the studio holds no elapsed time. */
export function useElapsed(startedAt: string | null): string {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(tick);
  }, []);
  const seconds = startedAt ? Math.max(0, Math.floor((now - Date.parse(startedAt)) / 1000)) : 0;
  const [hours, minutes, rest] = [Math.floor(seconds / 3600), Math.floor((seconds % 3600) / 60), seconds % 60];
  return [hours && `${hours} h`, (hours || minutes) && `${minutes} min`, `${rest} s`].filter(Boolean).join(" ");
}

/**
 * The change draft on a branch, with the call it starts: Run and Discard while it is a
 * draft, progress while it runs, and Optimus's answer when it came back without a commit. What may be done comes from the
 * studio's state; the only thing known here is whether another branch holds the run.
 */
export function OpenCardView({ branch, card, runningElsewhere, canChange }: { branch: string; card: OpenCard; runningElsewhere: string | null; canChange: boolean | undefined }) {
  const api = useApi();
  const queries = useQueryClient();
  const path = { params: { path: { branch } } };
  const act = (run: () => Promise<{ error?: unknown }>, fallback: string) => ({
    mutationFn: async () => ensureOk(await run(), fallback),
    onSettled: () => Promise.all([queries.invalidateQueries({ queryKey: cardsKey(branch) }), queries.invalidateQueries({ queryKey: branchesKey })]),
  });
  const submit = useMutation(act(() => api.POST("/api/project/branches/{branch}/card/submit", path), "The studio did not start the run."));
  const cancel = useMutation(act(() => api.DELETE("/api/project/branches/{branch}/card", path), "The studio did not cancel the card."));
  const settleRef = useRef<Settle | null>(null);
  const register = useCallback((settle: Settle | null) => void (settleRef.current = settle), []);
  const [settling, setSettling] = useState(false);
  /** Run sends what the form shows: it settles the form first and submits only a draft with an instruction, a count and every file placed. Optimus judges the rest. */
  const run = async () => {
    setSettling(true);
    try {
      if (await (settleRef.current?.() ?? true)) submit.mutate();
    } finally {
      setSettling(false);
    }
  };
  const elapsed = useElapsed(card.started_at);
  const failure = [submit, cancel].find((mutation) => mutation.isError)?.error;
  const exploring = card.kind !== "change";
  const integrating = card.kind === "integrate";
  const blocked = runningElsewhere !== null || submit.isPending || settling || card.replying;

  return (
    <Box component="section" aria-label="Open card" sx={{ ...panel, borderLeft: "3px solid #7AA7FF", display: "flex", flexDirection: "column", gap: 1.5 }}>
      <Typography component="h2" sx={sectionLabel}>{integrating ? "New integration" : exploring ? "New exploration" : "New change"}</Typography>
      <ChangeDraft branch={branch} card={card} locked={card.state !== "draft" || submit.isPending} register={register} />
      {card.refusal && <OptimusAnswer refusal={card.refusal} />}
      {card.state === "running" && (
        <Box role="status" sx={{ display: "flex", alignItems: "center", gap: 2 }}>
          <Typography sx={{ fontSize: 14, fontWeight: 600, color: "warning.main" }}>{`Working, ${elapsed}`}</Typography>
        </Box>
      )}
      {failure && <Alert severity="error">{failure.message}</Alert>}
      {card.state !== "running" && (
        <Box sx={{ display: "flex", alignItems: "center", gap: 1.5 }}>
          {canChange && (
            <Button variant="contained" disabled={blocked} onClick={() => void run()}>
              {integrating ? "Submit integration" : exploring ? "Submit exploration" : "Approve & Go"}
            </Button>
          )}
          <Button variant="outlined" color="inherit" disabled={cancel.isPending || submit.isPending || card.replying} onClick={() => cancel.mutate()}>
            Discard draft
          </Button>
          {canChange === false && <Typography sx={quiet}>{`Optimus does not list ${integrating ? "an integration" : exploring ? "an exploration" : "a change"} for this branch, so it cannot be run.`}</Typography>}
          {canChange && runningElsewhere !== null && <Typography sx={quiet}>{`Another branch is running (${runningElsewhere}). Run when it finishes.`}</Typography>}
        </Box>
      )}
    </Box>
  );
}

/** What Optimus answered to a change it did not complete, in its own words. */
function OptimusAnswer({ refusal }: { refusal: Refusal }) {
  return (
    <Alert severity="error" role="alert" aria-label="Optimus's answer">
      <Typography variant="body2" sx={{ fontWeight: 600 }}>{refusal.code}</Typography>
      <Typography variant="body2">{refusal.message}</Typography>
      {(refusal.fields ?? []).map((each, at) => (
        <Typography key={at} variant="body2">{`${each.field}: ${each.message}`}</Typography>
      ))}
    </Alert>
  );
}
