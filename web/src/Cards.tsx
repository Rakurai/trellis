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
  return (
    <Box sx={{ flex: 1, minHeight: 0, overflow: "auto" }}>
      <Box sx={{ p: 3, display: "flex", flexDirection: "column", gap: 2.5, maxWidth: 900 }}>
        {history.isPending && <CircularProgress aria-label="Loading cards" sx={{ m: "auto" }} />}
        {history.isError && <FailureAlert error={history.error} />}
        {shownReason && <Alert severity="info">{`Last run: ${shownReason}`}</Alert>}
        {scoringError && <Alert severity="warning">{`Scoring failed: ${scoringError}`}</Alert>}
        {open && <OpenCardView branch={branch} card={open} runningElsewhere={running && running.branch !== branch ? running.branch : null} />}
        {history.items.map((item, position) => (
          <HistoryCard key={item.id ?? `unreadable-${position}`} item={item} />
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
