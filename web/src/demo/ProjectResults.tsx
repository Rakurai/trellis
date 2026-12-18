import { useSyncExternalStore } from "react";
import { ResultsStrip } from "../MainResults";
import { useSession } from "./sessionContext";
import type { DemoSession } from "./session";

/**
 * The project's results as the reusable strip lists them. A result that made a Main revision says which, the latest marked as
 * current; once Main has a revision the others are marked as retained, and a run that failed says so. Before Main has one, the
 * strip also says what differs between the last two results.
 */
export function ResultsOfProject({ session, current }: { session: DemoSession; current?: string }) {
  const results = useSyncExternalStore(session.subscribe, session.results);
  const compared = useSyncExternalStore(session.subscribe, () => session.comparison());
  const latest = useSyncExternalStore(session.subscribe, () => session.mainNow()?.revision ?? null);
  return (
    <ResultsStrip
      current={current}
      results={results.map((result) => ({
        id: result.id,
        label: result.label,
        link: result.link,
        picture: result.picture,
        tag: result.failed
          ? { text: "Failed", accepted: false }
          : result.revision !== null
            ? { text: `Main ${result.revision}${result.simulated ? " · simulated competing change" : ""}`, accepted: result.revision === latest }
            : latest !== null
              ? { text: "Retained", accepted: false }
              : null,
      }))}
      change={latest === null && compared && current === undefined ? { earlier: compared.earlier.label, latest: compared.latest.label, differences: compared.differences } : null}
    />
  );
}

/** The strip above an open result. */
export function ResultsAbove({ current }: { current: string }) {
  const session = useSession();
  // An iteration an exploration brought is not one of Main's results, so Main's strip has no place to mark it.
  const ofMain = useSyncExternalStore(session.subscribe, () => session.results().some((each) => each.id === current));
  return ofMain ? <ResultsOfProject session={session} current={current} /> : null;
}
