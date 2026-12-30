import { Box, Button, Typography } from "@mui/material";
import type { Change, Json } from "./studio";
import { Section, str, asRecord } from "./EditFields";
import { stable } from "./RunEvidence";
import { conditionLabel, list, questionLabel, metricLabel, rubricOf } from "./metrics";
import { quiet } from "./theme";

/** The criteria a change was explored under, from durable reports whether or not they are dismissed. */
export function criteria(change: Change, reports: Json[]): { rubric: Json; conditions: Json[] } {
  const report = reports.find((r) => list(r.tries).some((t) => t.change === change.id));
  return { rubric: asRecord(rubricOf(change)), conditions: list(asRecord(report?.mandate).conditions) };
}
export const differ = (a: unknown, b: unknown): boolean => stable(a) !== stable(b);

/** One side's criteria as named questions, reductions and conditions. */
function Definition({ entry }: { entry: { rubric: Json; conditions: Json[] } }) {
  const questions = list(entry.rubric.questions);
  const summaries = list(entry.rubric.summaries);
  const groups: [string, string[]][] = [
    ["Questions", questions.map(questionLabel)],
    ["Reductions", summaries.map((each) => metricLabel(entry.rubric, str(each.id)))],
    ["Conditions", entry.conditions.map((each) => conditionLabel(each, entry.rubric))],
  ];
  return (
    <Box>
      {groups.map(([title, lines]) => (
        <Box key={title}>
          <Typography variant="subtitle2">{title}</Typography>
          {lines.length ? (
            lines.map((line, index) => (
              <Typography key={index} sx={{ ...quiet, overflowWrap: "anywhere" }}>
                {line}
              </Typography>
            ))
          ) : (
            <Typography sx={{ ...quiet, overflowWrap: "anywhere" }}>None</Typography>
          )}
        </Box>
      ))}
    </Box>
  );
}

export function Resolve({
  recipient,
  donor,
  reports,
  resolved,
  onResolve,
  protectRecipient,
}: {
  protectRecipient: boolean;
  recipient: Change;
  donor: Change;
  reports: Json[];
  resolved: boolean;
  onResolve: (rubric: Json | null, conditions: Json[]) => void;
}) {
  const a = criteria(recipient, reports);
  const b = criteria(donor, reports);
  const keepBoth = () => {
    const names = new Set([...list(a.rubric.questions), ...list(a.rubric.summaries)].map((q) => str(q.id)));
    const unique = (id: string) => {
      let next = id;
      while (names.has(next)) next = "donor_" + next;
      names.add(next);
      return next;
    };
    const questions = new Map(list(b.rubric.questions).map((q) => [str(q.id), unique(str(q.id))]));
    const summaries = new Map(list(b.rubric.summaries).map((q) => [str(q.id), unique(str(q.id))]));
    onResolve(
      {
        questions: [
          ...list(a.rubric.questions),
          ...list(b.rubric.questions).map((q) => ({ ...q, id: questions.get(str(q.id)) })),
        ],
        summaries: [
          ...list(a.rubric.summaries),
          ...list(b.rubric.summaries).map((q) => ({
            ...q,
            id: summaries.get(str(q.id)),
            question: questions.get(str(q.question)),
          })),
        ],
      },
      [
        ...a.conditions,
        ...b.conditions.map((c) => (c.summary_id ? { ...c, summary_id: summaries.get(str(c.summary_id)) } : c)),
      ],
    );
  };
  return (
    <Section
      title="Resolve criteria"
      note="The recipient and donor have different criteria. Copying replaces the current checks and conditions and clears the objective. Open a new branch to replace protected recipient criteria."
    >
      <Box sx={{ display: "grid", gridTemplateColumns: "repeat(2,minmax(0,1fr))", gap: 1 }}>
        {[a, b].map((entry, i) => (
          <Box key={i}>
            <Button disabled={i === 1 && protectRecipient} onClick={() => onResolve(entry.rubric, entry.conditions)}>
              Use {i ? "donor" : "recipient"}
            </Button>
            <Definition entry={entry} />
          </Box>
        ))}
      </Box>
      <Button onClick={keepBoth}>Keep both with distinct names</Button>
      <Button disabled={protectRecipient} onClick={() => onResolve({ questions: [], summaries: [] }, [])}>
        Drop both
      </Button>
      <Button onClick={() => onResolve(null, [])}>Keep current checks and conditions</Button>
      {resolved && (
        <Typography sx={{ ...quiet, overflowWrap: "anywhere" }}>Criteria resolved for this pair.</Typography>
      )}
    </Section>
  );
}
