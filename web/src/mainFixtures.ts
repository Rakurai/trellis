/**
 * Bodies of the Main acceptance routes (slice #169) as the studio sends them, written out for the component tests. The
 * wire contract is stated in `tests/main_support.py` and owned by the studio's Pydantic models.
 */

export const workflow = {
  nodes: [
    { id: "1", type: "LoadImage", title: "style_ref" },
    { id: "2", type: "SaveImage", title: null },
  ],
  links: [],
  image_slots: ["style_ref"],
};

export const passed = {
  check_id: "aesthetic-floor",
  label: "Aesthetic floor",
  kind: "required",
  scope: "per_output",
  slot_id: "output-1",
  verdict: "passed",
};

export const scoredSlot = (attemptId: string) => ({
  slot_id: "output-1",
  index: 1,
  status: "scored",
  scores: { aesthetic: 0.8125 },
  image: { kind: "available", url: `/api/project/attempts/${attemptId}/outputs/output-1/image` },
});

export const missedPolish = { check_id: "polish", label: "Polish", slot_id: "output-1", cause: "failed" };

export const source = (attemptId: string) => ({
  attempt_id: attemptId,
  link: `/results/${attemptId}`,
  conversation_position: { kind: "at_revision", revision: 4 },
});

/** The review of a result that qualifies. `offer` and the missed optional targets are replaced by `changes`. */
export function review(attemptId: string, changes: Record<string, unknown> = {}) {
  return {
    attempt_id: attemptId,
    source: source(attemptId),
    offer: { kind: "acceptable" },
    evidence: {
      run_config_version: "v1sha",
      evaluation_version: "ev-1",
      workflow,
      verdicts: [passed],
      slots: [scoredSlot(attemptId)],
      missed_optional_targets: [],
      review_token: "token-1",
    },
    ...changes,
  };
}

export const refused = (...refusals: object[]) => ({ kind: "refused", refusals });

export function revision(number: number, attemptId: string, changes: Record<string, unknown> = {}) {
  return {
    number,
    commit: "c0ffee",
    run_config_version: "v1sha",
    evaluation_version: "ev-1",
    workflow,
    verdicts: [passed],
    missed_optional_targets: [],
    source: source(attemptId),
    outputs: [scoredSlot(attemptId)],
    ...changes,
  };
}
