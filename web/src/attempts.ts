import { useQuery } from "@tanstack/react-query";
import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";
import type { components } from "./api/schema";

export type AttemptView = components["schemas"]["AttemptView"];
export type AttemptRef = components["schemas"]["AttemptRef"];
export type RunConfigView = components["schemas"]["RunConfigView"];

export const runConfigKey = ["run-config"] as const;
export const attemptKey = (attemptId: string) => ["attempt", attemptId] as const;

const REFRESH_MS = 1000;

/** The attempt, refreshed for as long as the server reports it running. */
export function useAttempt(attemptId: string | null) {
  const api = useApi();
  return useQuery({
    queryKey: attemptKey(attemptId ?? ""),
    enabled: attemptId !== null,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/project/attempts/{attempt_id}", {
        params: { path: { attempt_id: attemptId ?? "" } },
      });
      if (error || !data) throw new Error(failureMessage(error, "The attempt did not load."));
      return data;
    },
    refetchInterval: (query) => (query.state.data?.state === "running" ? REFRESH_MS : false),
  });
}

export type SlotDownload = components["schemas"]["SlotDownloadEntry"]["download"];
export const downloadsKey = (attemptId: string) => ["attempt", attemptId, "downloads"] as const;

/**
 * What the studio lists as savable for each output of one settled attempt, by slot id. The listing is read once per view of the
 * result and dropped when the result is left, so a reopened result asks again rather than offering links remembered from before.
 * A listing that cannot be read yields no entries, which leaves the result as it was with no download link.
 */
export function useDownloads(attemptId: string, enabled: boolean) {
  const api = useApi();
  const listing = useQuery({
    queryKey: downloadsKey(attemptId),
    enabled,
    staleTime: Infinity,
    gcTime: 0,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/project/attempts/{attempt_id}/downloads", {
        params: { path: { attempt_id: attemptId } },
      });
      if (error || !data) throw new Error(failureMessage(error, "The downloads did not load."));
      return new Map(data.slots.map((entry) => [entry.slot_id, entry.download] as const));
    },
  });
  return listing.data ?? null;
}
