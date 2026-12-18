import { useQueryClient } from "@tanstack/react-query";
import { createContext, useContext } from "react";
import { useNavigate } from "react-router-dom";
import { studioKey, type StudioView } from "./studio";

/** One project the directory offers by name, with a short line saying what it holds. */
export interface ListedProject {
  name: string;
  summary: string;
}

/**
 * A directory of named projects, supplied by a composition that has no filesystem to browse. Where it is supplied the studio
 * offers these names, a title for a new project and a way back to the list, in place of the path chooser. Each action answers
 * with the studio's new state; one that cannot be done rejects with the reason in words.
 */
export interface ProjectDirectory {
  list(): Promise<{ projects: ListedProject[]; suggestedTitle: string }>;
  open(name: string): Promise<StudioView>;
  create(title: string): Promise<StudioView>;
  close(): Promise<StudioView>;
}

/** The supplied directory, or null for the regular path chooser. */
export const ProjectDirectoryContext = createContext<ProjectDirectory | null>(null);

export function useProjectDirectory(): ProjectDirectory | null {
  return useContext(ProjectDirectoryContext);
}

/** Makes the studio's answer current and goes to its recorded location, so the gate shows the chooser or the workspace. */
export function useAdoptStudio() {
  const queries = useQueryClient();
  const navigate = useNavigate();
  return (view: StudioView) => {
    queries.setQueryData(studioKey, view);
    void navigate("/", { replace: true });
  };
}
