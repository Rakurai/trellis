import { useContext } from "react";
import { queryOptions, useQueries, useQuery } from "@tanstack/react-query";
import { FileProject, inspectMedia, useFileUrl, type Schema } from "./studio";
import { mediaKind, type Picture, type PictureSource } from "./pictureData";

type Facts = Schema["MediaFacts"];

export function temporary(facts?: Facts) {
  return facts?.issue === "busy" || facts?.issue === "cancelled" || facts?.issue === "unavailable";
}

export function assignmentProblem(facts?: Facts | null) {
  if (facts?.issue) return facts.reason || "Cannot verify this file.";
  if (facts?.kind === "video" && facts.has_audio) return "Choose a silent movie. Workflow inputs cannot preserve sound.";
}

export function checkAssignment(facts?: Facts | null) {
  const problem = assignmentProblem(facts);
  if (problem) throw new Error(problem);
}

export function mediaDetails(facts?: Facts | null) {
  if (!facts) return "";
  return [facts.duration_seconds != null && facts.duration_seconds.toFixed(2) + " s",
    facts.width && facts.height && facts.width + " × " + facts.height, facts.codec,
    facts.has_audio != null && (facts.has_audio ? "Sound" : "Silent")].filter(Boolean).join(" · ");
}

export type MediaRef = Readonly<{ project: string; source: PictureSource | { kind: "upload"; id: string } }>;

export function useMediaUrls() {
  const file = useFileUrl();
  return {
    poster: (path: string) => file(path, "poster"),
    download: (path: string) => file(path, "download"),
  };
}

/** Inspect on demand only. A new project never borrows another project's result. */
function inspection(project?: string, path?: string) {
  return queryOptions({
    queryKey: ["media", project, path],
    enabled: !!project && !!path,
    queryFn: ({signal}) => {
      if (!project || !path) throw new Error("Choose a project file.");
      return inspectMedia(project, path, signal);
    },
    staleTime: query => temporary(query.state.data) ? 0 : Infinity,
    retry: false,
  });
}

export function useMediaFacts(path: string | undefined, owner?: string) {
  const project = useContext(FileProject);
  return useQuery(inspection(project, !owner || owner === project ? path : undefined));
}

/** Older outputs may have only a movie suffix. Verify them before offering assignment. */
export function useAssignable(pictures: Picture[]) {
  const project = useContext(FileProject);
  const pending = pictures.filter(p => mediaKind(p.path, p.media_type) === "video" &&
    (!p.facts || temporary(p.facts)));
  const checks = useQueries({queries: pending.map(p => inspection(project, p.path))});
  return pictures.filter(p => {
    const index = pending.indexOf(p);
    const facts = index < 0 ? p.facts : checks[index]?.data;
    if (index >= 0 && facts?.kind !== "video") return false;
    return !assignmentProblem(facts);
  });
}
