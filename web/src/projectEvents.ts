import { useQueryClient } from "@tanstack/react-query";
import { useContext, useEffect } from "react";
import { EventsContext } from "./api/events";

/**
 * Opens the project event stream once for the workspace. Events only invalidate queries: the stream has no replay, so
 * `ready`, which arrives on every connection and reconnection, refetches everything the page shows.
 */
export function useProjectEvents() {
  const openStream = useContext(EventsContext);
  const queries = useQueryClient();
  useEffect(() => {
    if (!openStream) return;
    const stream = openStream("/api/project/events");
    const refetch = (key: string) => () => void queries.invalidateQueries({ queryKey: [key] });
    stream.addEventListener("ready", () => void queries.invalidateQueries());
    stream.addEventListener("branches", () => {
      refetch("branches")();
      refetch("cards")();
    });
    stream.addEventListener("thread", refetch("thread"));
    return () => stream.close();
  }, [openStream, queries]);
}
