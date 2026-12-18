import type { IterationRecord } from "./iteration";

/**
 * A retained iteration in the agreed semantics (`docs/design/studio-spec.md`, "Read an iteration"): one unmeasured, successful
 * directed execution that started from an earlier iteration. These are test fixtures for the card and its seam; the producer's
 * wire format is not fixed here, so nothing in this file is a response body. Each default states one distinct fact, so a test
 * that overrides one field cannot pass by reading another. The seed's requested value, "0", is a literal; it differs from the
 * attempt's recorded seed only as displayed evidence, and no test reconciles the two.
 */
export function iterationRecord(changes: Partial<IterationRecord> = {}): IterationRecord {
  return {
    id: "it-7f3a",
    title: "Rain on glass",
    request: { text: "Take composition from the first image, palette from the second and texture from the third, then raise the grain." },
    parent: { kind: "iteration", id: "it-2c91", workflow_version: "wf-41d0" },
    changes: {
      requested: [{ label: "Grain 0.2 to 0.4" }, { label: "Add a vignette" }],
      applied: [{ label: "Grain 0.2 to 0.4" }],
    },
    inputs: [
      { role: "composition", identity: "sha256:aa11", filename: "ref.png" },
      { role: "palette", identity: "sha256:bb22", filename: "ref.png" },
      { role: "texture", identity: "sha256:cc33", filename: "ref.png" },
    ],
    settings: [
      { name: "grain", requested: "0.4", effective: "0.4" },
      { name: "seed", requested: "0", effective: "1234" },
      { name: "steps", requested: "20", effective: "20" },
    ],
    execution: { status: "succeeded" },
    output: { state: "retained", identity: "sha256:dd44", url: "/api/project/iterations/it-7f3a/output" },
    assessment: { kind: "absent" },
    ...changes,
  };
}
