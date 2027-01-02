import { expect, it } from "vitest";
import { conditionLabel, metricLabel, questionLabel } from "./metrics";

const rubric = {
  questions: [{ id: "q1", text: "Sky is warm", type: "number" }],
  summaries: [
    { id: "warmth", question: "q1", operation: "median" },
    { id: "hot", question: "q1", operation: "fraction", predicate: { op: "ge", value: 3 } },
  ],
};

it("identifies the reduced question and shows a predicate only when specified", () => {
  expect(metricLabel(rubric, "warmth")).toMatch(/median/i);
  const fraction = metricLabel(rubric, "hot");
  expect(fraction).toContain("Sky is warm");
  expect(fraction).toMatch(/≥\s*3/);
  const bare = { ...rubric, summaries: [{ id: "hot", question: "q1", operation: "fraction" }] };
  expect(metricLabel(bare, "hot")).toMatch(/fraction/i);
  expect(metricLabel(bare, "hot")).not.toMatch(/[≥≤<>=≠]|unknown|undefined/);
  expect(metricLabel(rubric, "gone")).toBe("gone");
});

it("distinguishes a relative threshold from the same absolute threshold", () => {
  const condition = { type: "mechanical", summary_id: "warmth", comparator: "ge", threshold: 0.2 };
  const relative = conditionLabel({ ...condition, relative: "fractional_reduction" }, rubric);
  expect(relative).toMatch(/≥\s*0\.2/);
  expect(relative).toMatch(/baseline/i);
  expect(relative).not.toBe(conditionLabel(condition, rubric));
});

it("distinguishes otherwise identical checks by measurement settings and references", () => {
  const check = (threshold: number) => questionLabel({
    id: "q", text: "Contrast", scope: "output", measurement: "sharpness", parameters: { threshold },
  });
  expect(check(0)).toContain("0");
  expect(check(0)).not.toBe(check(1));
  const comparison = (reference: string) => conditionLabel({ type: "interpretive", text: "Matches", reference }, rubric);
  expect(comparison("C2")).toContain("C2");
  expect(comparison("C2")).not.toBe(comparison("C3"));
});
