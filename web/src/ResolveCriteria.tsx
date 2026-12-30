import { Box, Button, Typography } from "@mui/material";
import type { Change, Schema } from "./studio";
import { Section } from "./EditFields";
import { stable } from "./RunEvidence";
import { conditionLabel, questionLabel, metricLabel, rubricOf } from "./metrics";
import { quiet } from "./theme";

type Criteria = {
  rubric: Schema["DraftRubric"];
  conditions: NonNullable<Schema["Mandate"]["conditions"]>;
};

/** The criteria a change was explored under, from durable reports whether or not they are dismissed. */
export function criteria(change: Change, reports: Schema["Report"][]): Criteria {
  const report = reports.find((r) => r.tries?.some((t) => t.change === change.id));
  return { rubric: rubricOf(change), conditions: report?.mandate.conditions ?? [] };
}
export const differ = (a: unknown, b: unknown): boolean => stable(a) !== stable(b);

/** One side's criteria as named questions, reductions and conditions. */
function Definition({ entry }: { entry: Criteria }) {
  const questions = entry.rubric.questions ?? [];
  const summaries = entry.rubric.summaries ?? [];
  const groups: [string, string[]][] = [
    ["Questions", questions.map(questionLabel)],
    ["Reductions", summaries.map((each) => metricLabel(entry.rubric, each.id))],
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
  recipient: a,
  donor: b,
  resolved,
  onResolve,
  protectRecipient,
}: {
  protectRecipient: boolean;
  recipient: Criteria;
  donor: Criteria;
  resolved: boolean;
  onResolve: (rubric: Criteria["rubric"] | null, conditions: Criteria["conditions"]) => void;
}) {
  const keepBoth = () => {
    const names = new Set([...(a.rubric.questions ?? []), ...(a.rubric.summaries ?? [])].map((q) => q.id));
    const unique = (id: string) => {
      let next = id;
      while (names.has(next)) next = "donor_" + next;
      names.add(next);
      return next;
    };
    const questions = new Map((b.rubric.questions ?? []).map((q) => [q.id, unique(q.id)]));
    const summaries = new Map((b.rubric.summaries ?? []).map((q) => [q.id, unique(q.id)]));
    onResolve(
      {
        questions: [
          ...(a.rubric.questions ?? []),
          ...(b.rubric.questions ?? []).map((q) => ({ ...q, id: questions.get(q.id) ?? q.id })),
        ],
        summaries: [
          ...(a.rubric.summaries ?? []),
          ...(b.rubric.summaries ?? []).map((q) => ({
            ...q,
            id: summaries.get(q.id) ?? q.id,
            question: questions.get(q.question) ?? q.question,
          })),
        ],
      },
      [
        ...a.conditions,
        ...b.conditions.map((c) =>
          c.type === "mechanical" ? { ...c, summary_id: summaries.get(c.summary_id) ?? c.summary_id } : c,
        ),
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
