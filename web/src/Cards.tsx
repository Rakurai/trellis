import { Alert, Box, Button, CircularProgress, Typography } from "@mui/material";
import { useQuery } from "@tanstack/react-query";
import { useApi } from "./api/ApiContext";
import { CardMenu } from "./CardMenu";
import { Disclosure } from "./Disclosure";
import { Part } from "./Part";
import { OpenCardView } from "./OpenCard";
import { type Card, type CardOutput, short, unwrap, useBranches, useCards } from "./queries";
import { mono, panel, quiet } from "./theme";
import { usePinnedBottom } from "./usePinnedBottom";

/** A branch's cards oldest to newest, then its open card, scrolled to the newest. */
export function Cards({ branch }: { branch: string }) {
  const cards = useCards(branch);
  const running = useBranches().data?.run ?? null;
  const { scroller, content, onScroll } = usePinnedBottom();
  const { open, lastRun } = cards;
  const stopReason = lastRun?.stop_reason?.trim();
  // "change committed" says nothing the new card does not; a reason already shown on a failed open card is not repeated.
  const shownReason =
    open?.state === "running" || !stopReason || /^change committed\.?$/i.test(stopReason) || stopReason === open?.error?.message ? null : stopReason;
  const scoringError = open?.state === "running" ? null : lastRun?.scoring_error;
  return (
    <Box ref={scroller} onScroll={onScroll} sx={{ flex: 1, minHeight: 0, overflow: "auto" }}>
      <Box ref={content} sx={{ p: 3, display: "flex", flexDirection: "column", gap: 2.5, maxWidth: 900 }}>
        {cards.isPending && <CircularProgress aria-label="Loading cards" sx={{ m: "auto" }} />}
        {cards.isError && <Alert severity="error">{cards.error.message}</Alert>}
        {cards.hasNextPage && (
          <Button variant="outlined" color="inherit" disabled={cards.isFetchingNextPage} onClick={() => void cards.fetchNextPage()} sx={{ alignSelf: "center" }}>
            Show older
          </Button>
        )}
        {cards.cards.map((card, position) => (
          <CommitCard key={card.sha} card={card} branch={branch} newest={position === cards.cards.length - 1} />
        ))}
        {shownReason && <Alert severity="info">{`Last run: ${shownReason}`}</Alert>}
        {scoringError && <Alert severity="warning">{`Scoring failed: ${scoringError}`}</Alert>}
        {open && <OpenCardView branch={branch} card={open} runningElsewhere={running && running.branch !== branch ? running.branch : null} />}
        {cards.data && cards.cards.length === 0 && !open && (
          <Typography sx={{ fontSize: 15, color: "text.secondary" }}>
            {branch === "main" ? "What should this workflow do? Tell the agent in the conversation." : "This branch has no cards yet."}
          </Typography>
        )}
      </Box>
    </Box>
  );
}

const words = (name: string) => {
  const spaced = name.replaceAll("_", " ");
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
};
const figure = (value: number) => String(Number(value.toFixed(3)));
const scoreWords = (scores: Record<string, number>) => Object.entries(scores).map(([name, value]) => `${words(name)} ${figure(value)}`).join(" · ");

/** One commit: its images first and large, how it scored in words and numbers, a failed try with its reason, and the rest on request. */
export function CommitCard({ card, branch, newest }: { card: Card; branch: string; newest: boolean }) {
  const { abandoned } = card;
  return (
    <Box component="article" aria-label={card.title} sx={panel}>
      <Box sx={{ display: "flex", alignItems: "baseline", gap: 1, mb: 1.5 }}>
        <Typography component="h2" sx={{ flex: 1, fontSize: 15, fontWeight: 600, overflowWrap: "anywhere" }}>
          {card.title}
        </Typography>
        <Typography sx={{ ...mono, color: "text.secondary" }}>{short(card.sha)}</Typography>
        <CardMenu card={card} branch={branch} newest={newest} />
      </Box>
      {abandoned ? (
        <Alert severity="warning" sx={{ mb: 1 }}>
          {`Failed try: ${abandoned.reason.replaceAll("_", " ")}`}
          {abandoned.stage ? ` (stage ${abandoned.stage}` + (abandoned.attempts ? `, ${abandoned.attempts} attempts)` : ")") : ""}
        </Alert>
      ) : (
        <>
          <Images card={card} />
          <Typography sx={{ fontSize: 13.5, mt: 1.5 }}>
            {card.outcome === "unscored" ? "Not scored." : scoreWords(card.metrics)}
            {card.outcome === "measured" && !card.eligible && ". A required check did not pass."}
          </Typography>
        </>
      )}
      <Disclosure label="Details">
        <Details card={card} />
      </Disclosure>
    </Box>
  );
}

function Images({ card }: { card: Card }) {
  if (card.images_unavailable) return <Missing text={`Images unavailable: ${card.images_unavailable.message}`} />;
  return (
    <Box sx={{ display: "flex", flexWrap: "wrap", gap: 2 }}>
      {card.outputs.map((output, position) => (
        <Box key={position} sx={{ flex: card.outputs.length > 1 ? "0 1 calc(50% - 8px)" : "1 1 320px", maxWidth: 520 }}>
          {output.image.status === "available" ? (
            <Box component="img" src={output.image.url} alt={`${card.title}, image ${position + 1}`} sx={{ width: "100%", display: "block", borderRadius: "8px", bgcolor: "#101114" }} />
          ) : (
            <Missing text={`Image unavailable: ${output.image.message}`} />
          )}
          {output.error && <Typography sx={{ ...quiet, mt: 0.5 }}>{`Error: ${output.error}`}</Typography>}
        </Box>
      ))}
    </Box>
  );
}

const Missing = ({ text }: { text: string }) => <Typography sx={{ fontSize: 13, p: 2, border: "1px dashed #3A3F47", borderRadius: "8px" }}>{text}</Typography>;

/** Without a goal nothing is judged. comfy-opt records that as `goal_missing`; cards made before it did say `analyst_not_configured`. */
const NO_GOAL_KINDS = new Set(["goal_missing", "analyst_not_configured"]);

/** What the engine recorded for one output, as plain lines. Without a goal nothing is judged, which is not a missing analyst. */
function evidence(output: CardOutput, hasGoal: boolean): string[] {
  return [
    ...(output.scores ? [`Scores: ${scoreWords(output.scores)}`] : []),
    ...output.checks.map((check) => `Check ${check.name}: ${check.status}${check.reason ? ` (${check.reason})` : ""}`),
    ...Object.entries(output.detections ?? {}).map(([element, verdict]) => `Detection ${element}: ${verdict.replaceAll("_", " ")}`),
    ...(output.missing_evidence ?? []).filter((entry) => hasGoal || !NO_GOAL_KINDS.has(entry.kind)).map((entry) => `Missing evidence: ${entry.kind}${entry.target ? ` for ${entry.target}` : ""}`),
  ];
}

const block = { ...mono, m: 0, whiteSpace: "pre-wrap", overflowWrap: "anywhere", color: "text.secondary", maxHeight: 360, overflow: "auto" } as const;

/** Hypothesis, lesson, checks, goal and the workflow difference. The goal and the difference are read when the details open. */
function Details({ card }: { card: Card }) {
  const api = useApi();
  const detail = useQuery({
    queryKey: ["card", card.sha],
    queryFn: async () => unwrap(await api.GET("/api/project/cards/{sha}", { params: { path: { sha: card.sha } } }), "The studio did not read the card."),
  });
  const hasGoal = detail.data?.goal_yaml !== null;
  const checks = [
    ...Object.entries(card.constraints).map(([name, status]) => `${words(name)}: ${status}`),
    ...card.outputs.flatMap((output, position) => evidence(output, hasGoal).map((line) => (card.outputs.length > 1 ? `Image ${position + 1} · ${line}` : line))),
  ];
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
      {card.request && <Part name="Request"><Typography sx={{ fontSize: 13, whiteSpace: "pre-wrap" }}>{card.request}</Typography></Part>}
      {card.hypothesis && <Part name="Hypothesis"><Typography sx={{ fontSize: 13 }}>{card.hypothesis}</Typography></Part>}
      {card.lesson && <Part name="Lesson"><Typography sx={{ fontSize: 13 }}>{card.lesson}</Typography></Part>}
      <Part name="Checks">
        {checks.length === 0 ? <Typography sx={{ fontSize: 13 }}>No checks were recorded.</Typography> : checks.map((line) => <Typography key={line} sx={{ fontSize: 13 }}>{line}</Typography>)}
      </Part>
      {detail.isPending && <CircularProgress size={18} aria-label="Loading details" />}
      {detail.isError && <Alert severity="error">{detail.error.message}</Alert>}
      {detail.data && (
        <>
          <Part name="Goal">{detail.data.goal_yaml ? <Box component="pre" sx={block}>{detail.data.goal_yaml}</Box> : <Typography sx={{ fontSize: 13 }}>This commit has no goal, so its images were not judged.</Typography>}</Part>
          <Part name="Workflow difference">
            {detail.data.diff ? <Box component="pre" sx={block}>{detail.data.diff}</Box> : <Typography sx={{ fontSize: 13 }}>No file changed.</Typography>}
            {detail.data.diff_truncated && <Typography sx={quiet}>The difference is cut short.</Typography>}
          </Part>
        </>
      )}
    </Box>
  );
}
