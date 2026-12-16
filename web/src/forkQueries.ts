import { useMutation, useQuery } from "@tanstack/react-query";
import { useRef } from "react";
import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";
import type { components } from "./api/schema";

export type ForkView = components["schemas"]["ForkView"];
export type ForkPrefix = ForkView["prefix"];

/** Every query about forks starts with this, so one invalidation makes all of them current. */
export const forksKey = ["fork"] as const;
export const forkKey = (forkId: string) => [...forksKey, forkId] as const;
/** The fork's thread, under the same root as the Integration thread so a reconnect refetches both. */
export const forkThreadsKey = ["conversation", "fork"] as const;
export const forkThreadKey = (forkId: string) => [...forkThreadsKey, forkId] as const;

/** The idle fork workspace at an address; the studio's words when the address names no fork. */
export function useFork(forkId: string | null) {
  const api = useApi();
  return useQuery({
    queryKey: forkKey(forkId ?? ""),
    enabled: forkId !== null,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/project/forks/{fork_id}", { params: { path: { fork_id: forkId ?? "" } } });
      if (error || !data) throw new Error(failureMessage(error, "The fork did not load."));
      return data;
    },
  });
}

/**
 * Makes a workspace from a recorded result. The request identifier names one operator action: it is generated when the
 * action first starts, a retry or a second press reuses it, and success releases it so the next action is a new one.
 */
export function useMakeFork(attemptId: string, onMade: (fork: ForkView) => void) {
  const api = useApi();
  const requestId = useRef<string | null>(null);
  return useMutation({
    mutationFn: async () => {
      requestId.current ??= crypto.randomUUID();
      const { data, error } = await api.POST("/api/project/forks", { body: { request_id: requestId.current, attempt_id: attemptId } });
      if (error || !data) throw new Error(failureMessage(error, "The studio did not make the fork."));
      return data;
    },
    onSuccess: (fork) => {
      requestId.current = null;
      onMade(fork);
    },
  });
}
