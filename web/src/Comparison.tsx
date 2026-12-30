import { Box, Typography } from "@mui/material";
import { OutputFile, coverage, questionKey, show, stable, summaryRows, summaryText } from "./RunEvidence";
import type { Change, Json } from "./studio";
import { mono, quiet, sectionLabel } from "./theme";

/** A summary's identity across changes: its question's definition without the local id, plus operation and predicate. */
const summaryKey = (definition: Json | undefined, question: Json | undefined) =>
  `${questionKey(question)}|${definition?.operation}|${stable(definition?.predicate ?? null)}`;

const cell = { fontSize: 13, overflowWrap: "anywhere" } as const;

const method = (question: Json | undefined) =>
  !question ? "" : question.method === "measure" ? `measured${question.measurement ? ` (${question.measurement})` : ""}` : "judged";

/** What a side reports for one summary: value, coverage and how the question is answered. */
function Side({ row }: { row: ReturnType<typeof summaryRows>[number] | undefined }) {
  if (!row) return <Typography sx={{ ...cell, color: "text.secondary" }}>not defined here</Typography>;
  const { result, question, error } = row;
  if (error) return <Typography sx={{ ...cell, color: "error.main" }}>{`not computed: ${error}`}</Typography>;
  const value = result.value === null || result.value === undefined ? "n/a" : `${show(result.value)}${question?.unit ? ` ${question.unit}` : ""}`;
  return (
    <Box>
      <Typography sx={cell}>
        <b>{value}</b>
      </Typography>
      <Typography sx={quiet}>{`${coverage(result)}${method(question) ? ` · ${method(question)}` : ""}`}</Typography>
    </Box>
  );
}

const inputsText = (change: Change): string => {
  const inputs: Json = change.submission?.execution?.inputs ?? change.submission?.inputs ?? {};
  const names = Object.keys(inputs);
  return names.length === 0 ? "none" : names.map((name) => `${name}: ${[inputs[name]].flat().map((ref: Json) => ref?.path ?? show(ref)).join(", ")}`).join("; ");
};

const firstOutputs = (change: Change, max: number): Json[] => change.runs.flatMap((run) => run.outputs ?? []).slice(0, max);

const reference = (change: Change): Json | undefined => (change.companions ?? []).find((item: Json) => item.role === "reference_image");

/** A parent and its child side by side: definitions, inputs, methods, coverage and files. It states no verdict about comparability. */
export function Comparison({ parent, change }: { parent: Change; change: Change }) {
  const sides = [parent, change].map((item) => summaryRows(item.combined));
  const order: string[] = [];
  const maps = sides.map((rows) => {
    const map = new Map<string, (typeof rows)[number]>();
    for (const row of rows) {
      const key = summaryKey(row.definition, row.question);
      if (!map.has(key)) map.set(key, row);
      if (!order.includes(key)) order.push(key);
    }
    return map;
  });
  const grid = { display: "grid", gridTemplateColumns: "minmax(140px, 1.2fr) 1fr 1fr", gap: 1.25, alignItems: "start" } as const;
  const shownReference = reference(change);
  return (
    <Box aria-label={`Compare ${change.id} with ${parent.id}`} sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
      <Box sx={grid}>
        <Typography sx={sectionLabel}>Summary</Typography>
        <Typography sx={{ ...sectionLabel, ...mono }}>{`Parent ${parent.id}`}</Typography>
        <Typography sx={{ ...sectionLabel, ...mono }}>{`This ${change.id}`}</Typography>
        <Typography sx={quiet}>Inputs</Typography>
        <Typography sx={cell}>{inputsText(parent)}</Typography>
        <Typography sx={cell}>{inputsText(change)}</Typography>
        <Typography sx={quiet}>Sampling</Typography>
        <Typography sx={cell}>{stable(parent.effective_controls ?? {})}</Typography>
        <Typography sx={cell}>{stable(change.effective_controls ?? {})}</Typography>
        {order.length === 0 && (
          <Typography sx={{ ...quiet, gridColumn: "1 / -1" }}>Neither change has combined results yet.</Typography>
        )}
        {order.map((key) => {
          const one = maps[0]?.get(key);
          const other = maps[1]?.get(key);
          const basis = other ?? one;
          return [
            <Typography key={`${key}-name`} sx={cell}>
              {summaryText(basis?.definition, basis?.question)}
            </Typography>,
            <Side key={`${key}-parent`} row={one} />,
            <Side key={`${key}-child`} row={other} />,
          ];
        })}
        <Typography sx={quiet}>Files</Typography>
        {[parent, change].map((item) => {
          const outputs = firstOutputs(item, 4);
          return (
            <Box key={item.id}>
              <Box sx={{ display: "flex", flexWrap: "wrap", gap: 0.75 }}>
                {outputs.length === 0 ? <Typography sx={quiet}>no files</Typography> : outputs.map((output) => <OutputFile key={output.id} output={output} size={88} />)}
              </Box>
            </Box>
          );
        })}
      </Box>
      {shownReference && (
        <Box>
          <Typography sx={sectionLabel}>Reference image</Typography>
          <Typography sx={quiet}>Chosen preview kept with this change. It carries no score.</Typography>
          <OutputFile output={{ path: shownReference.path, media_type: "image/*" }} size={120} />
        </Box>
      )}
    </Box>
  );
}
