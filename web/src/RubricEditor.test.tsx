import { expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { RubricEditor, normalize } from "./RubricEditor";

const questions = [{ id: "q", type: "boolean", scope: "output", method: "judge" }];
const summary = { id: "s", question: "q", operation: "fraction" };

it("saves equals true immediately when a Boolean fraction is selected", () => {
  const onChange = vi.fn();
  const rubric = { questions, summaries: [{ ...summary, operation: "count" }] };
  render(<RubricEditor rubric={rubric} disabled={false} errors={[]} onChange={onChange} />);
  fireEvent.mouseDown(screen.getByRole("combobox", { name: "Operation" }));
  fireEvent.click(screen.getByRole("option", { name: "fraction" }));
  expect(onChange).toHaveBeenCalledWith({
    questions, summaries: [{ ...summary, predicate: { op: "eq", value: true } }],
  });
});

it("resets numeric thresholds for Boolean questions and preserves an explicit false comparison", () => {
  const explicit = { ...summary, id: "other", predicate: { op: "ne", value: false } };
  expect(normalize(questions, [{ ...summary, predicate: { op: "ge", value: 4 } }, explicit]).summaries)
    .toEqual([{ ...summary, predicate: { op: "eq", value: true } }, explicit]);
});
