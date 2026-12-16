import { useQueryClient } from "@tanstack/react-query";
import { useContext, useEffect } from "react";
import { EventsContext } from "./api/events";
import { threadKey } from "./conversationQueries";
import { forksKey, forkThreadsKey } from "./forkQueries";
import { versionsKey } from "./proposalQueries";

/**
 * Opens the project event stream once for the workspace and makes the stored state current when it reports a change.
 * Every event only invalidates a query, so a client that missed one converges when the stream returns and `ready` arrives.
 */
export function useProjectEvents() {
  const openStream = useContext(EventsContext);
  const queries = useQueryClient();
  useEffect(() => {
    if (!openStream) return;
    const stream = openStream("/api/project/events");
    const thread = () => void queries.invalidateQueries({ queryKey: threadKey });
    const versions = () => void queries.invalidateQueries({ queryKey: versionsKey });
    // A fork's address is stable, so its views and thread refetch whenever the stream returns or announces a fork.
    const forks = () => {
      void queries.invalidateQueries({ queryKey: forksKey });
      void queries.invalidateQueries({ queryKey: forkThreadsKey });
    };
    stream.addEventListener("ready", () => {
      thread();
      versions();
      forks();
    });
    stream.addEventListener("thread", thread);
    stream.addEventListener("proposal", versions);
    stream.addEventListener("fork", forks);
    return () => stream.close();
  }, [openStream, queries]);
}
