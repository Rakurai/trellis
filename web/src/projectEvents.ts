import { useQueryClient } from "@tanstack/react-query";
import { useContext, useEffect } from "react";
import { EventsContext } from "./api/events";
import { acceptanceKey } from "./AcceptanceRegion";
import { forksKey, forkThreadKey, forkThreadsKey, threadKey } from "./forkQueries";
import { revisionKey } from "./MainRevision";
import { runConfigKey } from "./attempts";
import { versionsKey } from "./proposalQueries";
import { studioKey } from "./studio";

const INTEGRATION = "integration";

/** The thread a `thread` event names, narrowed once from the untyped payload. Undefined when the payload names none. */
function threadNamed(data: unknown): string | undefined {
  if (typeof data !== "string") return undefined;
  let decoded: unknown;
  try {
    decoded = JSON.parse(data);
  } catch {
    return undefined;
  }
  if (typeof decoded !== "object" || decoded === null || !("thread" in decoded)) return undefined;
  return typeof decoded.thread === "string" ? decoded.thread : undefined;
}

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
    const versions = () => {
      void queries.invalidateQueries({ queryKey: versionsKey });
      void queries.invalidateQueries({ queryKey: runConfigKey });
    };
    // A fork's address is stable, so its views and thread refetch whenever the stream returns or announces a fork.
    const forks = () => {
      void queries.invalidateQueries({ queryKey: forksKey });
      void queries.invalidateQueries({ queryKey: forkThreadsKey });
    };
    const main = () => {
      void queries.invalidateQueries({ queryKey: studioKey });
      void queries.invalidateQueries({ queryKey: revisionKey });
      void queries.invalidateQueries({ queryKey: acceptanceKey });
    };
    stream.addEventListener("ready", () => {
      thread();
      versions();
      forks();
      main();
    });
    stream.addEventListener("main", main);
    stream.addEventListener("thread", (event) => {
      const named = threadNamed(event.data);
      if (named === undefined || named === INTEGRATION) return thread();
      // A fork's thread event is that fork's alone: its conversation and its own version list, nothing of Integration's.
      void queries.invalidateQueries({ queryKey: forkThreadKey(named) });
      void queries.invalidateQueries({ queryKey: [...versionsKey, named] });
    });
    stream.addEventListener("proposal", versions);
    stream.addEventListener("fork", forks);
    return () => stream.close();
  }, [openStream, queries]);
}
