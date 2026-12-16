import { useQuery } from "@tanstack/react-query";
import { useApi } from "./api/ApiContext";
import type { components } from "./api/schema";

export type ProjectView = components["schemas"]["ProjectView"];
export type StudioView = components["schemas"]["StudioView"];

export const studioKey = ["studio"] as const;

/** The studio's current state: the open project, if any, and the suggested directory. */
export function useStudio() {
  const api = useApi();
  return useQuery({
    queryKey: studioKey,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/studio");
      if (error || !data) throw new Error("The studio did not answer.");
      return data;
    },
  });
}

export type MainSummary = ProjectView["main"];
