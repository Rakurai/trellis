import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";
import type { components } from "./api/schema";
import { runConfigKey } from "./attempts";

type Schemas = components["schemas"];
export type VersionView = Schemas["VersionView"];
export type VersionSummary = Schemas["VersionSummary"];
export type Check = Schemas["Check"];
export type SaveRequest = Schemas["SaveRequest"];

export const versionsKey = ["proposal", "versions"] as const;

/** The word the studio's own assessment is shown as. */
export const readinessWord = { ready: "Ready", incomplete: "Not ready", unreadable: "Unreadable" } as const;

/** The shown form of a version identifier: the first seven characters of the commit id. */
export const shortId = (id: string) => id.slice(0, 7);

/** The saved versions, newest first: the Integration line's, or a fork's own line when `forkId` is given. */
export function useVersionList(forkId?: string) {
  const api = useApi();
  return useQuery({
    queryKey: forkId === undefined ? versionsKey : [...versionsKey, forkId],
    queryFn: async () => {
      const { data, error } =
        forkId === undefined
          ? await api.GET("/api/project/proposal/versions")
          : await api.GET("/api/project/forks/{fork_id}/proposal/versions", { params: { path: { fork_id: forkId } } });
      if (error || !data) throw new Error(failureMessage(error, "The versions did not load."));
      return data.versions;
    },
  });
}

/** One stored version. A version never changes, so a loaded one is never refetched. */
export function useVersion(id: string | undefined, forkId?: string) {
  const api = useApi();
  return useQuery({
    queryKey: ["proposal", "version", forkId ?? null, id],
    enabled: id !== undefined,
    staleTime: Infinity,
    queryFn: async () => {
      const { data, error } =
        forkId === undefined
          ? await api.GET("/api/project/proposal/versions/{version_id}", { params: { path: { version_id: id ?? "" } } })
          : await api.GET("/api/project/forks/{fork_id}/proposal/versions/{version_id}", {
              params: { path: { fork_id: forkId, version_id: id ?? "" } },
            });
      if (error || !data) throw new Error(failureMessage(error, "The version did not load."));
      return data;
    },
  });
}

export interface Save {
  /** The workflow file the operator supplied, or null to keep the displayed version's. */
  file: File | null;
  request: Omit<SaveRequest, "workflow">;
}

/** Saves the editable state as a version, then makes the list current. */
export function useSaveVersion(onSaved: (version: VersionView) => void) {
  const api = useApi();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: async ({ file, request }: Save) => {
      const workflow = file ? await file.text() : null;
      const { data, error } = await api.POST("/api/project/proposal/versions", { body: { ...request, workflow } });
      if (error || !data) throw new Error(failureMessage(error, "The studio did not save the version."));
      return data;
    },
    onSuccess: async ({ version }) => {
      // Select the saved version before anything awaits, so the result and the displayed version change together.
      onSaved(version);
      queries.setQueryData(["proposal", "version", null, version.id], version);
      void queries.invalidateQueries({ queryKey: runConfigKey });
      await queries.invalidateQueries({ queryKey: versionsKey });
    },
  });
}
