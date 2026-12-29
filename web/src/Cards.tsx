import { useLayoutEffect, useRef } from "react";
import { Box, Button, CircularProgress, Typography } from "@mui/material";
import { FailureAlert } from "./FailureBlock";
import { IntegrationStart } from "./IntegrationStart";
import { HistoryCard } from "./IterationCard";
import { NewChange } from "./NewChange";
import { OpenCardView } from "./OpenCard";
import { useBranches, useHistory, useOpenCard } from "./queries";

/** A branch's open card above the cards of its history, newest first as Optimus orders them, then older ones on request. */
export function Cards({ branch }: { branch: string }) {
  const history = useHistory(branch);
  const { open } = useOpenCard(branch);
  const listing = useBranches();
  const branches = listing.isError ? undefined : listing.data;
  const running = branches?.run ?? null;
  const listed = branches?.branches.find((each) => each.name === branch);
  // An exploration that has finished without a result kept reserves the branch until it is applied or discarded.
  const pending = history.items.find((item) => item.kind === "exploration" && item.state !== "running" && item.selected === null && item.actions.some((action) => action === "discard" || action === "apply"));
  const scroller = useRef<HTMLDivElement>(null);
  const stack = useRef<HTMLDivElement>(null);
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
    const restore = () => {
      const view = scroller.current;
      const place = anchor.current;
      if (view && place && view.scrollTop > 0 && place.card.isConnected) {
        const moved = place.card.getBoundingClientRect().top - place.top;
        if (moved !== 0) view.scrollTop += moved;
      }
      remember();
    };
    restore();
    // A newly inserted image can acquire its height well after React commits the card.
    if (!stack.current || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(restore);
    observer.observe(stack.current);
    return () => observer.disconnect();
  }, [count, newest, hasOpen]);
  return (
    <Box ref={scroller} onScroll={remember} sx={{ flex: 1, minHeight: 0, overflow: "auto", overflowAnchor: "none" }}>
      <Box ref={stack} sx={{ p: 3, display: "flex", flexDirection: "column", gap: 2.5, maxWidth: 900 }}>
        {history.isPending && <CircularProgress aria-label="Loading cards" sx={{ m: "auto" }} />}
        {history.isError && <FailureAlert error={history.error} />}
        {!open && listed && (listed.actions.includes("change") || listed.actions.includes("explore")) && <NewChange branch={branch} busy={running?.branch ?? null} actions={listed.actions} />}
        {!open && listed?.actions.includes("integrate") && <IntegrationStart branch={branch} />}
        {listed && listed.actions.length === 0 && pending && (
          <Typography role="status" sx={{ fontSize: 14, color: "text.secondary" }}>{`This branch is reserved by exploration ${pending.id}. Apply a result or discard it to free the branch.${open ? " The draft below stays available to edit." : ""}`}</Typography>
        )}
        {open && !(open.state === "running" && branches?.activity?.branch === branch) && <OpenCardView branch={branch} card={open} runningElsewhere={running && running.branch !== branch ? running.branch : null} canChange={branches?.activity ? undefined : listed?.actions.includes(open.kind)} />}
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
            {listed?.default && !listed.has_initial_artifact ? "What should this workflow do? Start a new change to say." : "This branch has no cards yet."}
          </Typography>
        )}
      </Box>
    </Box>
  );
}
