import type { components } from "../api/schema";
import type { FakeEntry } from "../fakeStudio";
import { iterationRecord } from "../iterationFixtures";
import type { IterationRecord } from "../iteration";
import { rainStudyImage } from "./landscape";

/**
 * The demo's starting examples. Everything here is synthetic and says so: the picture is drawn, not rendered, and the record
 * describes no run. Response bodies are typed against the generated schema.
 */

type Schemas = components["schemas"];

export const EXAMPLE_NAME = "Rain study";
export const EXAMPLE_SUMMARY = "Example · one retained result on Main";

const ATTEMPT_ID = "rain-study-1";
const POSITION = { kind: "at_revision", revision: 2 } as const;

const slot = {
  slot_id: "output-1",
  index: 1,
  status: "scored",
  scores: {},
  image: { kind: "available", url: rainStudyImage },
} satisfies Schemas["ScoredSlot"];

const attempt = {
  attempt_id: ATTEMPT_ID,
  state: "complete",
  failed: false,
  run_config_version: "demo-config",
  seeds: [0],
  output_count: 1,
  bindings: [],
  link: `/results/${ATTEMPT_ID}`,
  conversation_position: POSITION,
  can_fork: false,
  error_details: { state: "not_recorded" },
  explanation: null,
  result: { evaluation_version: "demo", evidence: { kind: "unrecorded" }, slots: [slot], conversation_position: POSITION, checks: {} },
} satisfies Schemas["AttemptView"];

const source = { attempt_id: ATTEMPT_ID, link: attempt.link, conversation_position: POSITION } satisfies Schemas["RevisionSource"];

const revision = {
  number: 1,
  commit: "demo-rain-1",
  run_config_version: attempt.run_config_version,
  evaluation_version: "demo",
  workflow: {
    nodes: [
      { id: "1", type: "EmptyLatentImage", title: null },
      { id: "2", type: "KSampler", title: null },
      { id: "3", type: "SaveImage", title: null },
    ],
    links: [],
    image_slots: [],
  },
  checks: {},
  source,
  outputs: [slot],
} satisfies Schemas["RevisionView"];

const review = {
  attempt_id: ATTEMPT_ID,
  source,
  offer: { kind: "refused", refusals: [{ kind: "main_has_revision", revision: 1, message: "Main already has revision 1, so this result cannot be accepted." }] },
  evidence: null,
} satisfies Schemas["AcceptanceReview"];

const entries: FakeEntry[] = [
  { kind: "operator", id: "message-1", text: "Show me the retained result for the rain study.", subject: { kind: "integration" } },
  {
    kind: "agent",
    id: "reply-1",
    message_id: "message-1",
    text: "The retained result is Main revision 1. Its image and iteration record are open in the workspace. To prepare the next version, tell me which images to borrow from, or use the example description.",
    state: "completed",
  },
];

/** The record the producer would report for the example's result. The seed is zero and stays zero: nothing here is resolved at random. */
const iteration: IterationRecord = iterationRecord({
  id: "it-rain-0001",
  title: "Rain study",
  request: { text: "A quiet lake under steady rain at dusk, with layered mountains and soft mist." },
  parent: { kind: "empty_origin" },
  changes: {
    requested: [{ label: "Steady rain at dusk" }, { label: "Layered mountains with mist" }],
    applied: [{ label: "Steady rain at dusk" }, { label: "Layered mountains with mist" }],
  },
  inputs: [{ role: "composition", identity: "demo:composition-1", filename: "synthetic-landscape.svg" }],
  settings: [
    { name: "seed", requested: "0", effective: "0" },
    { name: "steps", requested: "28", effective: "28" },
    { name: "size", requested: "1024 × 640", effective: "1024 × 640" },
  ],
  output: { state: "retained", identity: "demo:rain-study-output", url: rainStudyImage },
});

/** What the example project holds: its retained attempt, the Main revision that accepted it and the first conversation. */
export const rainStudy = {
  attemptId: ATTEMPT_ID,
  location: `results/${ATTEMPT_ID}`,
  attempts: { [ATTEMPT_ID]: attempt },
  main: { revisions: { 1: revision }, reviews: { [ATTEMPT_ID]: review } },
  entries,
  iteration,
};
