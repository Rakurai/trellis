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

/** The engine's own counts for one check across the run, as the result states them. */
export const recordedChecks = { "required.hat": { status: "passed", passed: 1, failed: 0, unverified: 0 } };

export const scoredSlot = (attemptId: string) => ({
  slot_id: "output-1",
  index: 1,
  status: "scored",
  scores: { aesthetic: 0.8125 },
  image: { kind: "available", url: `/api/project/attempts/${attemptId}/outputs/output-1/image` },
});

/** What the studio says when the engine recorded a check as unverified for a slot; the message is its own words. */
export const unverifiedWarning = {
  kind: "check_unverified",
  message: "required.hat could not be verified for Output 1.",
  check: "required.hat",
  slot_id: "output-1",
};

export const failedWarning = {
  kind: "check_failed",
  message: "required.hat failed for Output 1.",
  check: "required.hat",
  slot_id: "output-1",
};

export const unavailableImageWarning = {
  kind: "image_unavailable",
  message: "The retained image of Output 1 is no longer available.",
  check: null,
  slot_id: "output-1",
};

export const source = (attemptId: string) => ({
  attempt_id: attemptId,
  link: `/results/${attemptId}`,
  conversation_position: { kind: "at_revision", revision: 4 },
});

/** The review of a result the operator may accept. Any field is replaced by `changes`. */
export function review(attemptId: string, changes: Record<string, unknown> = {}) {
  return {
    attempt_id: attemptId,
    source: source(attemptId),
    offer: { kind: "acceptable" },
    evidence: {
      run_config_version: "v1sha",
      evaluation_version: "ev-1",
      workflow,
      checks: recordedChecks,
      slots: [scoredSlot(attemptId)],
      warnings: [],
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
    checks: recordedChecks,
    source: source(attemptId),
    outputs: [scoredSlot(attemptId)],
    ...changes,
  };
}
