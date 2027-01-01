import type { Change, Schema } from "./studio";

/** A file can be inspected independently of the sample that produced it. */
export type Picture = {
  path: string;
  label: string;
  change?: string;
  run?: string;
  runNumber?: number;
  sample?: string;
  /** The recorded sample and output identities. Only a managed sample's output has them, so only it can be locked. */
  sampleId?: string;
  outputId?: string;
  workspace?: string;
  seed?: string;
  reference?: boolean;
  late?: boolean;
  inputs?: Record<string, string>;
};

const filename = (path: string) => path.split("/").pop() || path;
const image = (path: string) => /\.(png|jpe?g|webp|gif|avif)$/i.test(path);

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
      if (!(output.media_type?.startsWith("image/") || (!output.media_type && image(output.path)))) continue;
      const sample = samples.get(output.sample);
      const seeds = Object.entries(sample?.submitted_seeds ?? {});
      pictures.push({
        ...source,
        path: output.path,
        label: filename(output.path),
        sample: sample ? String(sample.number) : output.sample,
        ...(sample ? { sampleId: sample.id, outputId: output.id } : {}),
        seed: seeds.length > 1 ? seeds.map(([key, value]) => key + " " + value).join(", ") : seeds[0]?.[1],
      });
    }
    for (const path of run.late_files ?? []) {
      if (image(path)) pictures.push({ ...source, late: true, path, label: filename(path) + " · unrecorded" });
    }
  }
  for (const companion of change.companions ?? []) {
    if (companion.role === "reference_image") {
      pictures.unshift({ change: change.id, reference: true, path: companion.path, label: filename(companion.path) + " · reference" });
    }
  }
  return pictures;
}

export function workspacePictures(workspace: Schema["Workspace"]): Picture[] {
  return (workspace.previews ?? []).map(path => ({ path, label: filename(path), workspace: workspace.id }));
}
