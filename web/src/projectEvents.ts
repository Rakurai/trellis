import { useQueryClient } from "@tanstack/react-query";
import { useContext, useEffect } from "react";
import { cardsKey, threadKey } from "./queries";
import { useUnsentStore } from "./unsent";
import { EventsContext } from "./api/events";

/**
 * Opens the project event stream once for the workspace. Events only invalidate queries: the stream has no replay, so
 * `ready`, which arrives on every connection and reconnection, refetches everything the page shows.
 */
export function useProjectEvents() {
  const openStream = useContext(EventsContext);
  const queries = useQueryClient();
  const unsent = useUnsentStore();
  useEffect(() => {
    if (!openStream) return;
    const stream = openStream("/api/project/events");
    const refetch = (key: string) => () => void queries.invalidateQueries({ queryKey: [key] });
    stream.addEventListener("ready", () => void queries.invalidateQueries());
    stream.addEventListener("branches", () => {
      refetch("branches")();
      refetch("cards")();
      refetch("items")();
      refetch("integration-sources")();
    });
    stream.addEventListener("retired", (event) => {
      const { branch } = JSON.parse(event.data) as { branch: string };
      unsent.write(branch, "");
      queries.removeQueries({ queryKey: ["draft-form", branch] });
      queries.removeQueries({ queryKey: threadKey(branch) });
      queries.removeQueries({ queryKey: cardsKey(branch) });
    });
    stream.addEventListener("thread", refetch("thread"));
    return () => stream.close();
  }, [openStream, queries, unsent]);
}
