import { Alert, Box, Button, Typography } from "@mui/material";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { useApi } from "./api/ApiContext";
import { AttachmentThumb } from "./Attachment";
import { ChangeDraft, useVerdict, type Settle } from "./ChangeDraft";
import { Part } from "./Part";
import { branchesKey, cardsKey, ensureOk, short, type OpenCard, type Refusal } from "./queries";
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

const plural = (count: number) => `${count} new ${count === 1 ? "card" : "cards"}`;

/**
 * The card the agent is preparing on a branch, in words, with the run it starts: Submit and Cancel while it is a draft,
 * Stop while it runs, the studio's message and Submit again when the run ended without finishing. What may be done comes
 * from the studio's state; the only thing known here is whether another branch holds the run.
 */
export function OpenCardView({ branch, card, runningElsewhere }: { branch: string; card: OpenCard; runningElsewhere: string | null }) {
  const api = useApi();
  const queries = useQueryClient();
  const path = { params: { path: { branch } } };
  const act = (run: () => Promise<{ error?: unknown }>, fallback: string) => ({
    mutationFn: async () => ensureOk(await run(), fallback),
    onSettled: () => Promise.all([queries.invalidateQueries({ queryKey: cardsKey(branch) }), queries.invalidateQueries({ queryKey: branchesKey })]),
  });
  const submit = useMutation(act(() => api.POST("/api/project/branches/{branch}/card/submit", path), "The studio did not start the run."));
  const stop = useMutation(act(() => api.POST("/api/project/branches/{branch}/card/stop", path), "The studio did not stop the run."));
  const cancel = useMutation(act(() => api.DELETE("/api/project/branches/{branch}/card", path), "The studio did not cancel the card."));
  const settleRef = useRef<Settle | null>(null);
  const register = useCallback((settle: Settle | null) => void (settleRef.current = settle), []);
  const [settling, setSettling] = useState(false);
  /** Approve & Go sends what the form shows: it settles the form first and submits only a valid draft with every file placed. */
  const approve = async () => {
    setSettling(true);
    try {
      if (await (settleRef.current?.() ?? true)) submit.mutate();
    } finally {
      setSettling(false);
    }
  };
  const elapsed = useElapsed(card.started_at);
  const experiment = card.kind === "experiment";
  const verdict = useVerdict(branch, !experiment);
  const unassigned = card.files.some((file) => !file.input);
  const failure = [submit, stop, cancel].find((mutation) => mutation.isError)?.error;
  const { error } = card;
  const blocked = runningElsewhere !== null || submit.isPending || settling || (!experiment && (card.replying || verdict.data?.valid !== true || unassigned));

  return (
    <Box component="section" aria-label="Open card" sx={{ ...panel, borderLeft: "3px solid #7AA7FF", display: "flex", flexDirection: "column", gap: 1.5 }}>
      <Typography component="h2" sx={sectionLabel}>{experiment ? "Next experiment" : "Next change"}</Typography>
      {experiment ? (
        <>
          <Part name="Idea">{card.change || "Explore toward the goal on its own."}</Part>
          <Part name="Goal">
            {card.goal_words.length > 0 ? (
              <Box component="ul" sx={{ m: 0, pl: 2.5 }}>
                {card.goal_words.map((line) => (
                  <Typography component="li" key={line} sx={{ fontSize: 13.5 }}>{line}</Typography>
                ))}
              </Box>
            ) : (
              "The goal stays as it is."
            )}
          </Part>
        </>
      ) : (
        <ChangeDraft branch={branch} card={card} locked={card.state !== "draft"} register={register} />
      )}
      {experiment && card.files.length > 0 && (
        <Part name="Files">
          <Box component="ul" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexWrap: "wrap", gap: 1.5 }}>
            {card.files.map((file) => (
              <Box component="li" key={file.dest} sx={{ display: "flex", flexDirection: "column", gap: 0.5 }}>
                <AttachmentThumb id={file.attachment} name={file.dest ?? file.name} />
                <Typography sx={quiet}>{file.dest}</Typography>
              </Box>
            ))}
          </Box>
        </Part>
      )}

      {card.refusal && <OptimusAnswer refusal={card.refusal} />}
      {card.state === "running" && (
        <Box role="status" sx={{ display: "flex", alignItems: "center", gap: 2 }}>
          <Typography sx={{ fontSize: 14, fontWeight: 600, color: "warning.main" }}>{`Working, ${elapsed}`}</Typography>
          {experiment && <Typography sx={{ fontSize: 13.5 }}>{plural(card.new_cards)}</Typography>}
          <Button variant="outlined" color="inherit" disabled={stop.isPending || stop.isSuccess} onClick={() => stop.mutate()} sx={{ ml: "auto" }}>
            {stop.isSuccess ? "Stopping" : "Stop"}
          </Button>
        </Box>
      )}
      {card.state === "failed" && error && <RunFailure error={error} experiment={experiment} newCards={card.new_cards} />}
      {failure && <Alert severity="error">{failure.message}</Alert>}
      {card.state !== "running" && (
        <Box sx={{ display: "flex", alignItems: "center", gap: 1.5 }}>
          <Button variant="contained" disabled={blocked} onClick={() => (experiment ? submit.mutate() : void approve())}>
            {experiment ? (card.state === "failed" ? "Submit again" : "Submit") : "Approve & Go"}
          </Button>
          <Button variant="outlined" color="inherit" disabled={cancel.isPending} onClick={() => cancel.mutate()}>
            Cancel
          </Button>
          {runningElsewhere !== null && <Typography sx={quiet}>{`Another branch is running (${runningElsewhere}). ${experiment ? "Submit" : "Approve & Go"} when it finishes.`}</Typography>}
        </Box>
      )}
    </Box>
  );
}

/** Why a run ended without its cards: stopped by the operator is not a fault, and a finished search says why it stopped. */
function RunFailure({ error, experiment, newCards }: { error: NonNullable<OpenCard["error"]>; experiment: boolean; newCards: number }) {
  if (error.code === "interrupted") {
    return <Alert severity="info">{`Stopped by the operator.${newCards > 0 ? ` ${plural(newCards)} kept.` : ""}`}</Alert>;
  }
  if (error.code === "no_commit") {
    return (
      <Alert severity="warning">
        {error.message}
        {experiment && " A changed goal, or changed limits in clo/policy.yaml, starts a new experiment."}
      </Alert>
    );
  }
  return <Alert severity="error">{error.message}</Alert>;
}

/** What Optimus answered to a change it did not complete, in its own words. */
function OptimusAnswer({ refusal }: { refusal: Refusal }) {
  return (
    <Alert severity="error" role="alert" aria-label="Optimus's answer">
      <Typography variant="body2" sx={{ fontWeight: 600 }}>{refusal.code}</Typography>
      <Typography variant="body2">{refusal.message}</Typography>
      {refusal.guidance && <Typography variant="body2">{refusal.guidance}</Typography>}
      {refusal.lesson && <Typography variant="body2">{`Lesson: ${refusal.lesson}`}</Typography>}
      {refusal.last_durable && <Typography variant="body2">{`Last commit kept: ${short(refusal.last_durable)}`}</Typography>}
      {refusal.errors.map((each, at) => (
        <Typography key={at} variant="body2">{`${each.path} (${each.code}): ${each.correction}`}</Typography>
      ))}
    </Alert>
  );
}
