import { useContext } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileProject, inspectMedia, useFileUrl } from "./studio";
import type { PictureSource } from "./pictureData";

export type MediaRef = Readonly<{ project: string; source: PictureSource | { kind: "upload"; id: string } }>;

export function useMediaUrls() {
  const file = useFileUrl();
  return {
    poster: (path: string) => file(path, "poster"),
    download: (path: string) => file(path, "download"),
  };
}

/** Inspect on demand only. A new project never borrows another project's result. */
export function useMediaFacts(path: string | undefined, owner?: string) {
  const project = useContext(FileProject);
  return useQuery({
    queryKey: ["media", project, path],
    enabled: !!project && !!path && (!owner || owner === project),
    queryFn: ({signal}) => {
      if (!project || !path) throw new Error("Choose a project file.");
      return inspectMedia(project, path, signal);
    },
    staleTime: Infinity,
    retry: false,
  }).data;
}
