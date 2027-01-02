import { expect, it } from "vitest";
import { conditionLabel, metricLabel, questionLabel } from "./metrics";

const rubric = {
  questions: [{ id: "q1", text: "Sky is warm", type: "number" }],
  summaries: [
    { id: "warmth", question: "q1", operation: "median" },
    { id: "hot", question: "q1", operation: "fraction", predicate: { op: "ge", value: 3 } },
  ],
};

it("names a metric by its question and reduction with the identifier last", () => {
  expect(metricLabel(rubric, "warmth")).toBe("Median of Sky is warm (warmth)");
  expect(metricLabel(rubric, "hot")).toBe("Fraction where Sky is warm ≥ 3 (hot)");
  expect(metricLabel(rubric, "gone")).toBe("gone");
  const bare = { ...rubric, summaries: [{ id: "share", question: "q1", operation: "fraction" }] };
  expect(metricLabel(bare, "share")).toBe("Fraction where Sky is warm (share)");
});

it("labels a condition with its comparator, threshold and baseline comparison", () => {
  const condition = {
    type: "mechanical",
    summary_id: "warmth",
    comparator: "ge",
    threshold: 0.2,
    relative: "fractional_reduction",
  };
  expect(conditionLabel(condition, rubric)).toBe(
    "Median of Sky is warm (warmth) ≥ 0.2 (fractional reduction from baseline)",
  );
  expect(conditionLabel({ type: "interpretive", text: "Looks right" }, rubric)).toBe("Looks right");
});

it("distinguishes checks with the same name but different measurement settings and references", () => {
  const check = { id: "q", text: "Contrast", scope: "output", measurement: "sharpness", parameters: { threshold: 0 } };
  expect(questionLabel(check)).toContain("sharpness · output · threshold = 0");
  expect(conditionLabel({ type: "interpretive", text: "Matches", reference: "C2" }, rubric)).toContain("reference C2");
});
