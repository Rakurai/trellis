import { Alert, Box, Button, CircularProgress, Typography } from "@mui/material";
import { CardMenu } from "./CardMenu";
import { Disclosure } from "./Disclosure";
import { FailureAlert } from "./FailureBlock";
import { ExplorationCard } from "./Exploration";
import { OpenCardView } from "./OpenCard";
import { Details } from "./RecordDetails";
import { type RecordCard, type UnreadableRecord, short, useBranches, useOpenCard, useRecordDetail, useRecords } from "./queries";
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
        {cards.isError && <FailureAlert error={cards.error} />}
        {cards.hasNextPage && (
          <Button variant="outlined" color="inherit" disabled={cards.isFetchingNextPage} onClick={() => void cards.fetchNextPage()} sx={{ alignSelf: "center" }}>
            Show older
          </Button>
        )}
        {cards.cards.map((card, position) =>
          card.status === "unreadable" ? (
            <UnreadableCard key={card.commit ?? `unreadable-${position}`} card={card} />
          ) : isExploration(card) ? (
            <ExplorationCard key={card.commit} card={card} title={titleOf(card)} branch={branch} newest={position === cards.cards.length - 1} />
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
      {card.kind === "change" && <Outcome card={card} />}
      <Disclosure label="Details">
        <Details commit={card.commit} />
      </Disclosure>
    </Box>
  );
}

/** "Not scored", with the reason Optimus recorded when the record gives one; nothing is invented. */
function UnscoredNote({ commit }: { commit: string }) {
  const detail = useRecordDetail(commit);
  const reason = detail.data?.lesson_absent_reason;
  const text = detail.isError ? "Not scored. The reason could not be read." : reason ? `Not scored: ${reason}` : "Not scored.";
  return <Typography sx={{ fontSize: 13.5 }}>{text}</Typography>;
}

/** The recorded measurement status and counts, as written: no verdict is derived from them. */
function Outcome({ card }: { card: RecordCard }) {
  const counts = Object.entries(card.counts ?? {}).filter(([name]) => name === "completed" || name === "abandoned");
  return (
    <>
      {card.measurement_status === "unscored" ? (
        <UnscoredNote commit={card.commit} />
      ) : (
        card.measurement_status && <Typography sx={{ fontSize: 13.5 }}>{`Measurement: ${card.measurement_status}`}</Typography>
      )}
      {counts.length > 0 && <Typography sx={{ fontSize: 13.5 }}>{counts.map(([name, count]) => `${name} ${count}`).join(" · ")}</Typography>}
    </>
  );
}
