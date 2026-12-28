import { useLayoutEffect, useRef } from "react";
import { Alert, Box, Button, CircularProgress, Typography } from "@mui/material";
import { FailureAlert } from "./FailureBlock";
import { HistoryCard } from "./IterationCard";
import { OpenCardView } from "./OpenCard";
import { useBranches, useHistory, useOpenCard } from "./queries";

/** A branch's open card above the cards of its history, newest first as Optimus orders them, then older ones on request. */
export function Cards({ branch }: { branch: string }) {
  const history = useHistory(branch);
  const { open, lastRun } = useOpenCard(branch);
  const running = useBranches().data?.run ?? null;
  const stopReason = lastRun?.stop_reason?.trim();
  // "change committed" says nothing the new card does not; a reason already shown on a failed open card is not repeated.
  const shownReason =
    open?.state === "running" || !stopReason || /^change committed\.?$/i.test(stopReason) || stopReason === open?.error?.message ? null : stopReason;
  const scoringError = open?.state === "running" ? null : lastRun?.scoring_error;
  const scroller = useRef<HTMLDivElement>(null);
  const anchor = useRef<{ card: Element; top: number } | null>(null);
  // The reader's place is the card at the top of the view. Native scroll anchoring is off (below) so only this adjusts.
  const remember = () => {
    const view = scroller.current;
    if (!view) return;
    const edge = view.getBoundingClientRect().top;
    const card = [...view.querySelectorAll("article")].find((candidate) => candidate.getBoundingClientRect().bottom > edge);
    anchor.current = card ? { card, top: card.getBoundingClientRect().top } : null;
  };
  const count = history.items.length;
  const newest = history.items[0]?.id;
  const hasOpen = open !== null;
  useLayoutEffect(() => {
    const view = scroller.current;
    const place = anchor.current;
    if (view && place && view.scrollTop > 0 && place.card.isConnected) {
      const moved = place.card.getBoundingClientRect().top - place.top;
      if (moved !== 0) view.scrollTop += moved;
    }
    remember();
  }, [count, newest, hasOpen]);
  return (
    <Box ref={scroller} onScroll={remember} sx={{ flex: 1, minHeight: 0, overflow: "auto", overflowAnchor: "none" }}>
      <Box sx={{ p: 3, display: "flex", flexDirection: "column", gap: 2.5, maxWidth: 900 }}>
        {history.isPending && <CircularProgress aria-label="Loading cards" sx={{ m: "auto" }} />}
        {history.isError && <FailureAlert error={history.error} />}
        {shownReason && <Alert severity="info">{`Last run: ${shownReason}`}</Alert>}
        {scoringError && <Alert severity="warning">{`Scoring failed: ${scoringError}`}</Alert>}
        {open && <OpenCardView branch={branch} card={open} runningElsewhere={running && running.branch !== branch ? running.branch : null} />}
        {history.items.map((item) => (
          <HistoryCard key={item.id} item={item} />
        ))}
        {history.hasNextPage && (
          <Button variant="outlined" color="inherit" disabled={history.isFetchingNextPage} onClick={() => void history.fetchNextPage()} sx={{ alignSelf: "center" }}>
            Show older
          </Button>
        )}
        {history.data && history.items.length === 0 && !open && (
          <Typography sx={{ fontSize: 15, color: "text.secondary" }}>
            {branch === "main" ? "What should this workflow do? Tell the agent in the conversation." : "This branch has no cards yet."}
          </Typography>
        )}
      </Box>
    </Box>
  );
}
