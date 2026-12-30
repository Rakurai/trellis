import { Box, Typography } from "@mui/material";
import { changePictures } from "./pictureData";
import { PictureTile } from "./Pictures";
import { PictureRow, coverage, inputsText, show, stable, summaryRows, summaryText } from "./RunEvidence";
import type { Change, Json } from "./studio";
import { mono, quiet, sectionLabel } from "./theme";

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

function Bindings({change}: {change: Change}) {
  const initial = change.repeat_inputs ?? {};
  return <Box>
    <Typography sx={cell}>{inputsText(initial)}</Typography>
    {change.runs.filter(run => stable(run.effective_inputs ?? {}) !== stable(initial)).map(run =>
      <Typography key={run.id} sx={cell}>Run {run.id} differs · {inputsText(run.effective_inputs)}</Typography>)}
  </Box>;
}

const reference = (change: Change) => (change.companions ?? []).find((item: Json) => item.role === "reference_image");

/** A parent and its child side by side: definitions, inputs, methods, coverage and files. It states no verdict about comparability. */
export function Comparison({ parent, change }: { parent: Change; change: Change }) {
  const sides = [parent, change].map((item) => summaryRows(item.combined));
  const order: number[] = [];
  const maps = sides.map((rows) => {
    const map = new Map<number, (typeof rows)[number]>();
    for (const row of rows) {
      const key = row.comparison;
      if (!map.has(key)) map.set(key, row);
      if (!order.includes(key)) order.push(key);
    }
    return map;
  });
  const grid = { display: "grid", gridTemplateColumns: "minmax(0,1.2fr) minmax(0,1fr) minmax(0,1fr)", gap: 1.25, alignItems: "start" } as const;
  const shownReference = reference(change);
  const referencePicture = shownReference ? changePictures(change).find((item) => item.path === shownReference.path) : undefined;
  return (
    <Box aria-label={`Compare ${change.id} with ${parent.id}`} sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
      <Box sx={grid}>
        <Typography sx={sectionLabel}>Summary</Typography>
        <Typography sx={{ ...sectionLabel, ...mono }}>{`Parent ${parent.id}`}</Typography>
        <Typography sx={{ ...sectionLabel, ...mono }}>{`This ${change.id}`}</Typography>
        <Typography sx={quiet}>Inputs</Typography>
        <Bindings change={parent} />
        <Bindings change={change} />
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
          const pictures = changePictures(item).filter((picture) => picture.path !== reference(item)?.path);
          return (
            <Box key={item.id} sx={{ minWidth: 0 }}>
              {pictures.length === 0 ? <Typography sx={quiet}>no files</Typography> : <PictureRow pictures={pictures} label={`Pictures of ${item.id}`} />}
            </Box>
          );
        })}
      </Box>
      {shownReference && (
        <Box>
          <Typography sx={sectionLabel}>Reference image</Typography>
          <Typography sx={quiet}>Chosen preview kept with this change. It carries no score.</Typography>
          {referencePicture && <PictureTile picture={referencePicture} gallery={changePictures(change)} compact />}
        </Box>
      )}
    </Box>
  );
}
