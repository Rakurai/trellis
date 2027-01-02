import type { Change, Json, Schema } from "./studio";
import { asRecord, asList, str } from "./EditFields";

export const COMPARATORS: [string, string][] = [
  ["lt", "<"],
  ["le", "≤"],
  ["eq", "="],
  ["ne", "≠"],
  ["ge", "≥"],
  ["gt", ">"],
];
export const RELATIVES: [string, string][] = [
  ["", "Absolute"],
  ["difference", "Difference from baseline"],
  ["fractional_reduction", "Fractional reduction from baseline"],
  ["fractional_increase", "Fractional increase from baseline"],
];
const REDUCTIONS: Record<string, string> = {
  count: "Count of",
  median: "Median of",
  range: "Range of",
  fraction: "Fraction where",
};

export const list = (value: unknown): Json[] => asList(value).map(asRecord);
export const shown = (value: unknown): string =>
  value === undefined || value === null ? "unknown" : typeof value === "object" ? JSON.stringify(value) : String(value);

/** The criteria later work inherits: the approved extensions when present, else the original rubric. */
export const rubricOf = (change: Change | undefined): Schema["DraftRubric"] =>
  change?.evaluation?.effective ?? change?.rubric ?? { questions: [], summaries: [] };

const symbol = (comparator: unknown): string => COMPARATORS.find(([v]) => v === comparator)?.[1] ?? str(comparator);

/** A question by what it asks, with its identifier second. */
export function questionLabel(question: Json): string {
  const id = str(question.id);
  const name = str(question.text) && question.text !== id ? `${str(question.text)} (${id})` : id;
  const details = [name, question.method, question.measurement, question.scope, question.type, question.unit];
  if (question.min != null) details.push(`min ${shown(question.min)}`);
  if (question.max != null) details.push(`max ${shown(question.max)}`);
  if (asList(question.choices).length) details.push(`choices ${asList(question.choices).map(shown).join(", ")}`);
  for (const [key, value] of Object.entries(asRecord(question.parameters))) details.push(`${key} = ${shown(value)}`);
  return details.filter(Boolean).join(" · ");
}

/**
 * A summary as the question it reduces and how: "Median of Sky is warm (warmth)".
 * Falls back to the identifier when the rubric no longer lists the summary.
 */
export function metricLabel(rubric: unknown, summaryId: string): string {
  const { questions, summaries } = asRecord(rubric);
  const summary = list(summaries).find((each) => each.id === summaryId);
  if (!summary) return summaryId;
  const question = list(questions).find((each) => each.id === summary.question);
  const name = str(question?.text) || str(question?.measurement) || str(summary.question);
  const predicate = asRecord(summary.predicate);
  const subject = summary.operation === "fraction" && predicate.op ? `${name} ${symbol(predicate.op)} ${shown(predicate.value)}` : name;
  return `${REDUCTIONS[str(summary.operation)] ?? str(summary.operation)} ${subject} (${summaryId})`;
}

/** A condition as its metric, comparator, threshold and what it is compared with. */
export function conditionLabel(condition: Json, rubric: unknown): string {
  if (condition.type === "interpretive")
    return [str(condition.text), condition.reference && `reference ${str(condition.reference)}`]
      .filter(Boolean)
      .join(" · ");
  const against = RELATIVES.find(([v]) => v && v === condition.relative)?.[1].toLowerCase();
  return `${metricLabel(rubric, str(condition.summary_id))} ${symbol(condition.comparator)} ${shown(condition.threshold)}${against ? ` (${against})` : ""}`;
}
