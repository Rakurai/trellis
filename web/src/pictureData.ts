import type { Args, Change, Schema } from "./studio";

/** A file can be inspected independently of the sample that produced it. */
export type PictureSource = NonNullable<Args<"send">["pictures"]>[number];
export type Picture = PictureSource & {
  label: string;
  media_type?: string;
  facts?: Schema["MediaFacts"];
  change?: string;
  run?: string;
  runNumber?: number;
  sample?: string;
  /** The recorded sample and output identities. Only a managed sample's output has them, so only it can be locked. */
  sampleId?: string;
  outputId?: string;
  workspace?: string;
  seed?: string;
  inputs?: Record<string, string>;
};

export function sourceOf(p: PictureSource): PictureSource {
  const { path } = p;
  if (p.kind === "preview") return { kind: p.kind, path, workspace: p.workspace };
  if (p.kind === "reference") return { kind: p.kind, path, change: p.change };
  return { kind: p.kind, path, change: p.change, run: p.run };
}

export const sourceKey = (p: PictureSource) => JSON.stringify(sourceOf(p));

const filename = (path: string) => path.split("/").pop() || path;
/** Presentation hint only. The service authorizes each file and verifies inline types. */
export function mediaKind(path: string, mime?: string) {
  if (mime) return mime.startsWith("image/") ? "image" : mime.startsWith("video/") ? "video" : "unknown";
  if (/\.(mp4|m4v|mov|webm|mkv)$/i.test(path)) return "video";
  return /\.(png|jpe?g|webp|gif|avif|bmp)$/i.test(path) ? "image" : "unknown";
}

const typeLabel = (p: Picture) => ({ image: "Still", video: "Video", unknown: "File" })[mediaKind(p.path, p.media_type ?? p.facts?.media_type)];

/** Type and, for a movie, its verified single frame and recorded duration. Unknown frame counts say nothing. Aligns under every tile. */
export function captionOf(p: Picture): string {
  const video = p.facts?.kind === "video" ? p.facts : undefined;
  const seconds = video?.duration_seconds;
  const frames = video?.frame_count;
  return [typeLabel(p), frames === 1 && "1 frame", typeof seconds === "number" && `${seconds.toFixed(2)} s`]
    .filter(Boolean)
    .join(" · ");
}

/**
 * A short line for comparison and history: run position within its version, sample, type, duration and the seed.
 * The run label counts runs of one version, so it is never a run identity. Exact identities belong in Details.
 */
export function shortLabel(p: Picture): string {
  const origin = p.kind === "reference" ? "Reference" : p.kind === "preview" ? "Preview" : p.kind === "late" ? "Unrecorded" : undefined;
  return [
    origin,
    p.runNumber !== undefined ? `Run ${p.runNumber}` : p.run && `Run ${p.run}`,
    p.sample && `Sample ${p.sample}`,
    captionOf(p),
    p.seed && `seed ${p.seed}`,
  ].filter(Boolean).join(" · ");
}

/** Keep unrelated files independent, including unpaired evidence without a managed sample. */
export function outputGroups(pictures: Picture[]) {
  const groups = new Map<string, Picture[]>();
  for (const picture of pictures) {
    const key = picture.kind === "output" && picture.sampleId
      ? JSON.stringify([picture.change, picture.run, picture.sampleId])
      : sourceKey(picture);
    const group = groups.get(key);
    if (group) group.push(picture);
    else groups.set(key, [picture]);
  }
  return [...groups.values()];
}

/**
 * One change's cumulative gallery: a reference first, then every run's files oldest run first, so more samples
 * extend the gallery and never replace it. Runs arrive newest first; run numbers count from the earliest.
 */
export function changePictures(change: Change): Picture[] {
  const pictures: Picture[] = [];
  for (const [index, run] of [...change.runs].reverse().entries()) {
    const inputs = Object.fromEntries(Object.entries(run.effective_inputs ?? {}).map(
      ([name, value]) => [name, [value].flat().map(ref => ref.path).join(", ")],
    ));
    const source = { change: change.id, run: run.id, runNumber: index + 1, inputs };
    const samples = new Map(run.samples?.map(sample => [sample.id, sample]));
    for (const output of run.outputs ?? []) {
      if (output.media_type?.startsWith("text/") || output.media_type === "application/json") continue;
      const sample = samples.get(output.sample);
      const seeds = Object.entries(sample?.submitted_seeds ?? {});
      pictures.push({
        ...source,
        kind: "output",
        media_type: output.media?.media_type ?? output.media_type,
        facts: output.media ?? undefined,
        path: output.path,
        label: filename(output.path),
        sample: sample ? String(sample.number) : output.sample,
        ...(sample ? { sampleId: sample.id, outputId: output.id } : {}),
        seed: seeds.length > 1 ? seeds.map(([key, value]) => key + " " + value).join(", ") : seeds[0]?.[1],
      });
    }
    for (const path of run.late_files ?? []) {
      if (mediaKind(path) !== "unknown") pictures.push({ ...source, kind: "late", path, label: filename(path) + " · unrecorded" });
    }
  }
  for (const companion of change.companions ?? []) {
    if (companion.role === "reference_image") {
      pictures.unshift({ change: change.id, kind: "reference", path: companion.path, label: filename(companion.path) + " · reference" });
    }
  }
  return pictures;
}

export function workspacePictures(workspace: Schema["Workspace"]): Picture[] {
  return (workspace.previews ?? []).map(path => ({ kind: "preview", path, label: filename(path), workspace: workspace.id }));
}
