import { Alert, Box, Button, CircularProgress, Typography } from "@mui/material";
import { CardMenu } from "./CardMenu";
import { Disclosure } from "./Disclosure";
import { Part } from "./Part";
import { OpenCardView } from "./OpenCard";
import { type RecordCard, type RecordDetail, type UnreadableRecord, short, useBranches, useOpenCard, useRecordDetail, useRecords } from "./queries";
import { mono, panel } from "./theme";
import { usePinnedBottom } from "./usePinnedBottom";

/** A branch's cards as clo history returned them, oldest to newest, then its open card, scrolled to the newest. */
export function Cards({ branch }: { branch: string }) {
  const cards = useRecords(branch);
  const { open, lastRun } = useOpenCard(branch);
  const running = useBranches().data?.run ?? null;
  const { scroller, content, onScroll } = usePinnedBottom();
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
        {cards.cards.map((card, position) =>
          card.status === "unreadable" ? (
            <UnreadableCard key={card.commit ?? `unreadable-${position}`} card={card} />
          ) : (
            <CommitCard key={card.commit} card={card} branch={branch} newest={position === cards.cards.length - 1} />
          ),
        )}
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

const block = { ...mono, m: 0, whiteSpace: "pre-wrap", overflowWrap: "anywhere", color: "text.secondary", maxHeight: 360, overflow: "auto" } as const;

const isExploration = (card: RecordCard) => card.kind === "adoption" || card.kind.startsWith("optimization_");

/** The name a card goes by: a change by its request's first line, the others by what they are. */
function titleOf(card: RecordCard): string {
  if (card.kind === "project_setup") return `Project setup ${card.project_name ?? short(card.commit)}`;
  if (isExploration(card)) return `Exploration ${card.optimization_id ?? short(card.commit)}`;
  return card.request?.split("\n", 1)[0]?.trim() || `Change ${short(card.commit)}`;
}

function UnreadableCard({ card }: { card: UnreadableRecord }) {
  return (
    <Box component="article" aria-label={card.commit ? `Unreadable card ${short(card.commit)}` : "Unreadable card"} sx={panel}>
      <Typography component="h2" sx={{ fontSize: 15, fontWeight: 600, mb: 1 }}>
        {card.commit ? `Unreadable card ${short(card.commit)}` : "Unreadable card"}
      </Typography>
      <Typography sx={{ fontSize: 13.5, overflowWrap: "anywhere" }}>{card.message}</Typography>
    </Box>
  );
}

/** One card of the history: its name and commit, what it says about itself, and the record on request. */
export function CommitCard({ card, branch, newest }: { card: RecordCard; branch: string; newest: boolean }) {
  const title = titleOf(card);
  return (
    <Box component="article" aria-label={title} sx={panel}>
      <Box sx={{ display: "flex", alignItems: "baseline", gap: 1, mb: 1.5 }}>
        <Typography component="h2" sx={{ flex: 1, fontSize: 15, fontWeight: 600, overflowWrap: "anywhere" }}>
          {title}
        </Typography>
        <Typography sx={{ ...mono, color: "text.secondary" }}>{short(card.commit)}</Typography>
        <CardMenu commit={card.commit} title={title} branch={branch} newest={newest} />
      </Box>
      {isExploration(card) && card.state && <Typography sx={{ fontSize: 13.5 }}>{card.state}</Typography>}
      {card.kind === "change" && <Outcome card={card} />}
      <Disclosure label="Details">
        <Details commit={card.commit} />
      </Disclosure>
    </Box>
  );
}

/** The recorded measurement status and counts, as written: no verdict is derived from them. */
function Outcome({ card }: { card: RecordCard }) {
  const counts = Object.entries(card.counts ?? {}).filter(([name]) => name === "completed" || name === "abandoned");
  return (
    <>
      {card.measurement_status === "unscored" ? (
        <Typography sx={{ fontSize: 13.5 }}>Not scored.</Typography>
      ) : (
        card.measurement_status && <Typography sx={{ fontSize: 13.5 }}>{`Measurement: ${card.measurement_status}`}</Typography>
      )}
      {counts.length > 0 && <Typography sx={{ fontSize: 13.5 }}>{counts.map(([name, count]) => `${name} ${count}`).join(" · ")}</Typography>}
    </>
  );
}

const summaryLine = (summary: RecordDetail["summaries"][number]) =>
  `${summary.summary_id}: ${summary.value === null || summary.value === undefined ? "no value" : String(summary.value)} (${summary.available ?? 0} of ${summary.total ?? 0} available, ${summary.missing ?? 0} missing)`;

/** One recorded answer as the operator reads it; a value is shown as recorded, so 0 stays 0. */
function answerText(observation: RecordDetail["observations"][number]): string {
  if (observation.availability !== "available") return `Unavailable (${observation.reason ?? observation.availability})`;
  const { value } = observation;
  if (value === true) return "Yes";
  if (value === false) return "No";
  if (value === "") return "Empty answer";
  return typeof value === "string" ? value : JSON.stringify(value);
}

/** Request, hypothesis, intervention, every answer, summaries, lesson, the difference and the rubric, read when the details open. */
function Details({ commit }: { commit: string }) {
  const detail = useRecordDetail(commit);
  if (detail.isPending) return <CircularProgress size={18} aria-label="Loading details" />;
  if (detail.isError) return <Alert severity="error">{detail.error.message}</Alert>;
  const record = detail.data;
  const questions = new Map((record.rubric?.questions ?? []).map((question) => [question.question_id, question.text ?? question.question_id]));
  const observationLine = (observation: RecordDetail["observations"][number]) => {
    const text = questions.get(observation.question_id) ?? observation.question_id;
    const output = observation.subject.output_id;
    return `${text}${typeof output === "string" ? ` · ${output}` : ""}: ${answerText(observation)}`;
  };
  const outputIds = new Set(record.outputs.map((output) => output.output_id));
  const general = record.observations.filter((observation) => !outputIds.has(observation.subject.output_id as string));
  const request = record.request;
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
      {(request?.instruction || request?.context) && (
        <Part name="Request">
          <Box>
            {request.instruction && <Typography sx={{ fontSize: 13, whiteSpace: "pre-wrap" }}>{request.instruction}</Typography>}
            {request.context && <Typography sx={{ fontSize: 13, whiteSpace: "pre-wrap" }}>{request.context}</Typography>}
          </Box>
        </Part>
      )}
      {record.hypothesis && <Part name="Hypothesis"><Typography sx={{ fontSize: 13 }}>{record.hypothesis}</Typography></Part>}
      {record.intervention && <Part name="Intervention"><Typography sx={{ fontSize: 13 }}>{record.intervention}</Typography></Part>}
      {record.outputs.map((output) => {
        const own = record.observations.filter((observation) => observation.subject.output_id === output.output_id);
        return (
          <Part key={output.output_id} name={`Output ${output.output_id}`}>
            {own.length === 0 && <Typography sx={{ fontSize: 13 }}>No observations.</Typography>}
            {own.map((observation, position) => <Typography key={position} sx={{ fontSize: 13 }}>{observationLine(observation)}</Typography>)}
          </Part>
        );
      })}
      {general.length > 0 && (
        <Part name="Observations">
          {general.map((observation, position) => <Typography key={position} sx={{ fontSize: 13 }}>{observationLine(observation)}</Typography>)}
        </Part>
      )}
      {record.summaries.length > 0 && (
        <Part name="Summaries">
          {record.summaries.map((summary) => <Typography key={summary.summary_id} sx={{ fontSize: 13 }}>{summaryLine(summary)}</Typography>)}
        </Part>
      )}
      {record.lesson ? (
        <Part name="Lesson"><Typography sx={{ fontSize: 13 }}>{record.lesson}</Typography></Part>
      ) : (
        record.lesson_absent_reason && <Typography sx={{ fontSize: 13 }}>{`No lesson: ${record.lesson_absent_reason}`}</Typography>
      )}
      {record.diff?.patch && <Part name="Workflow difference"><Box component="pre" sx={block}>{record.diff.patch}</Box></Part>}
      {record.rubric && record.rubric.questions.length > 0 && (
        <Part name="Rubric">
          {record.rubric.questions.map((question) => <Typography key={question.question_id} sx={{ fontSize: 13 }}>{question.text ?? question.question_id}</Typography>)}
        </Part>
      )}
    </Box>
  );
}
