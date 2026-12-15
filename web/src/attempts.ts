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
