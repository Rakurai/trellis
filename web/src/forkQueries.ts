import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";
import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";
import type { components } from "./api/schema";

export type ForkView = components["schemas"]["ForkView"];
export type ForkPrefix = ForkView["prefix"];
export type ListedFork = components["schemas"]["ForkList"]["forks"][number];

/** Every query about forks starts with this, so one invalidation makes all of them current. */
export const forksKey = ["fork"] as const;
/** The project's fork list. It sits under `forksKey`, so the `fork` event, a reconnect and a rename all refetch it. */
export const forkListKey = [...forksKey, "list"] as const;
export const forkKey = (forkId: string) => [...forksKey, forkId] as const;
/** The query key of the Integration thread, shared by the conversation and the project event stream. */
export const threadKey = ["conversation", "integration"] as const;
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

/** The Integration thread, or the thread of the fork `forkId` names. Every reader of one thread shares one read. */
export function useThread(forkId: string | undefined, enabled = true) {
  const api = useApi();
  return useQuery({
    queryKey: forkId === undefined ? threadKey : forkThreadKey(forkId),
    enabled,
    queryFn: async () => {
      const { data, error } =
        forkId === undefined
          ? await api.GET("/api/project/conversations/integration")
          : await api.GET("/api/project/forks/{fork_id}/conversation", { params: { path: { fork_id: forkId } } });
      if (error || !data) throw new Error(failureMessage(error, "The conversation did not load."));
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

/** The project's forks in the order the studio decides: oldest first. */
export function useForkList() {
  const api = useApi();
  return useQuery({
    queryKey: forkListKey,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/project/forks");
      if (error || !data) throw new Error(failureMessage(error, "The forks did not load."));
      return data.forks;
    },
  });
}

/**
 * Renames the fork with the title as typed; the studio trims and judges it. Success makes the fork, the list and the
 * fork's conversation current, so the title changes in the sidebar, the header and the conversation heading together.
 */
export function useRenameFork(forkId: string, onRenamed: () => void) {
  const api = useApi();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: async (title: string) => {
      const { data, error } = await api.PUT("/api/project/forks/{fork_id}/title", { params: { path: { fork_id: forkId } }, body: { title } });
      if (error || !data) throw new Error(failureMessage(error, "The studio did not rename the fork."));
      return data;
    },
    onSuccess: async (fork) => {
      queries.setQueryData(forkKey(forkId), fork);
      onRenamed();
      await Promise.all([
        queries.invalidateQueries({ queryKey: forkListKey }),
        queries.invalidateQueries({ queryKey: forkThreadKey(forkId) }),
      ]);
    },
  });
}
