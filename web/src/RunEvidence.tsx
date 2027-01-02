import { mediaDetails } from "./media";
import ChevronLeft from "@mui/icons-material/ChevronLeft";
import ChevronRight from "@mui/icons-material/ChevronRight";
import { Box, Chip, IconButton, Link, Typography } from "@mui/material";
import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { captionOf, outputGroups, sourceKey, changePictures, type Picture } from "./pictureData";
import { PictureTile } from "./Pictures";
import { useFileUrl, type Change, type Schema } from "./studio";
import { mono, quiet, sectionLabel } from "./theme";

/** Evidence display for runs, samples, files and answers. Everything shown is what Loam recorded; nothing is ranked or judged. */

export const stable = (value: unknown): string => {
  if (Array.isArray(value)) return `[${value.map(stable).join(",")}]`;
  if (value !== null && typeof value === "object") {
    return `{${Object.entries(value)
      .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
      .map(([key, item]) => `${JSON.stringify(key)}:${stable(item)}`)
      .join(",")}}`;
  }
  return JSON.stringify(value ?? null);
};

/** A displayed value: absent is distinct from zero, false and empty text. */
export const show = (value: unknown): string => {
  if (value === null || value === undefined) return "—";
  if (typeof value === "string") return value === "" ? "(empty text)" : value;
  if (typeof value === "number") return Number.isInteger(value) ? String(value) : String(Number(value.toPrecision(6)));
  if (typeof value === "boolean") return value ? "true" : "false";
  return stable(value);
};

export const when = (time: unknown): string => {
  if (typeof time !== "string") return "";
  const date = new Date(time);
  return Number.isNaN(date.getTime()) ? time : date.toLocaleString();
};

export const outcomeColor = (outcome: unknown): "success" | "error" | "warning" | "default" =>
  outcome === "completed" ? "success" : outcome === "failed" ? "error" : outcome === "stopped" ? "warning" : "default";

export const outcomeLabel = (record: {
  interrupted?: boolean;
  outcome?: string | null;
  ended_at?: string | null;
  queued?: boolean;
  started_at?: string | null;
}): string => {
  if (record.interrupted) return "interrupted";
  if (record.outcome) return String(record.outcome);
  return record.ended_at ? "ended" : record.queued ? "queued" : record.started_at ? "unfinished" : "accepted";
};

const usageText = (usage: Schema["Usage"]): string =>
  [
    usage.role,usage.model,
    typeof usage.elapsed_ms === "number" ? `${(usage.elapsed_ms / 1000).toFixed(1)} s` : null,
    typeof usage.input_tokens === "number" || typeof usage.output_tokens === "number"
      ? `${show(usage.input_tokens)} in / ${show(usage.output_tokens)} out tokens`
      : null,
    typeof usage.cost_usd === "number" ? `$${usage.cost_usd.toFixed(4)}` : null,
  ]
    .filter(Boolean)
    .join(" · ");

/** What a record spent, one line per recorded entry; absent measurements are left out, never shown as zero. */
export function Usage({ items }: { items: Schema["Usage"][] | undefined }) {
  if (!items || items.length === 0) return null;
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.25 }}>
      {items.map((usage, position) => (
        <Typography key={position} sx={{ fontSize: 12, color: "text.secondary", overflowWrap: "anywhere" }}>
          {usageText(usage)}
        </Typography>
      ))}
    </Box>
  );
}

const label = { ...sectionLabel, mb: 0.5 } as const;
const line = { fontSize: 13, overflowWrap: "anywhere" } as const;

type Cause = Schema["Diagnostic"] | Schema["DiagnosticRef"];

export function correctionLabel({ number, stage }: Schema["Correction"]) {
  return `Correction ${number} · ${stage ? "After " + stage + " failed" : "Failure stage unknown"}`;
}

export function diagnosticMessage(item: Schema["Diagnostic"]) {
  // Loam may attribute the diagnostic to a sample. The adapter retains the node in details.
  const node = item.details?.node;
  const kind = item.details?.class_type;
  const where = typeof node === "string" || typeof node === "number"
    ? [typeof kind === "string" ? kind : null, `node ${node}`].filter(Boolean).join(" ")
    : item.subject;
  return where ? `${where} · ${item.message}` : item.message;
}

export function failureEvidence(change: Change) {
  const diagnostics = (change.diagnostics ?? []).flatMap((item) =>
    "run" in item ? change.runs.find((run) => run.id === item.run)?.diagnostics ?? [item] : [item],
  );
  const failedRun = change.outcome === "failed" && change.runs.find(run =>
    run.origin === "construction" && run.outcome === "failed" &&
    change.diagnostics?.some(item => "run" in item && item.run === run.id));
  // Earlier attempts can leave dependency messages ahead of the terminal render.
  const messages = (failedRun ? failedRun.diagnostics ?? [] : diagnostics)
    .filter((item): item is Schema["Diagnostic"] => "message" in item && !!item.message);
  const cause = messages.findLast(item => item.category === "candidate") ?? messages.at(-1);
  return { diagnostics, cause, renderFailure: !!failedRun };
}

export function Diagnostics({ items, subject }: { items: Cause[] | undefined; subject?: string }) {
  const shown = (items ?? []).filter((item) => subject === undefined || ("subject" in item && item.subject === subject));
  if (shown.length === 0) return null;
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.25 }}>
      {shown.map((item, position) => (
        <Typography key={position} sx={{ ...line, color: "error.main" }}>
          {"run" in item ? `Cause recorded on run ${item.run}` : `${item.category}: ${diagnosticMessage(item)}`}
        </Typography>
      ))}
    </Box>
  );
}

function FileLink({ path }: {path:string}) {
  const fileUrl = useFileUrl();
  return <Link href={fileUrl(path)} target="_blank" rel="noreferrer" title={path} sx={{ ...line, ...mono }}>
    {path.split("/").pop() || path}
  </Link>;
}

/** The type and duration under a tile, on a line of fixed height so captions stay aligned across tiles. */
function Caption({ picture, detailed }: { picture: Picture; detailed: boolean }) {
  const details = detailed && picture.facts?.kind === "video" ? mediaDetails(picture.facts) : "";
  return <Typography variant="caption" noWrap component="div" title={details || undefined} sx={{ minHeight: "1.5em", color: "text.secondary" }}>
    {captionOf(picture)}{picture.facts?.has_audio != null && (picture.facts.has_audio ? " · Sound" : " · Silent")}
  </Typography>;
}

/** One row of picture tiles that scrolls sideways, with buttons for readers who cannot drag or swipe. */
export function PictureRow({ pictures, label = "Pictures", after, compact = true, others = [], wrap = false }: { pictures: Picture[]; compact?: boolean; label?: string; after?: (picture: Picture) => ReactNode; others?: { path: string; media_type?: string }[]; wrap?: boolean }) {
  const row = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState(false);
  const length = pictures.length + others.length;
  useLayoutEffect(() => {
    const el = row.current;
    if (!el || wrap) return;
    const measure = () => setMore(el.scrollWidth > (el.parentElement?.clientWidth ?? el.clientWidth));
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    measure();
    return () => observer.disconnect();
  }, [length, compact, more, wrap]);
  const scroll = (direction: number) => row.current?.scrollBy?.({ left: direction * 240, behavior: "smooth" });
  if (!length) return null;
  return (
    <Box sx={{ display: "flex", alignItems: "center", gap: 0.5 }}>
      {!wrap && more && <IconButton size="small" aria-label={`Scroll ${label.toLowerCase()} left`} onClick={() => scroll(-1)}><ChevronLeft/></IconButton>}
      <Box ref={row} role="group" aria-label={label} tabIndex={0} sx={{ display: "flex", gap: 0.75, alignItems: "center", flexWrap: wrap ? "wrap" : "nowrap", overflowX: wrap ? "visible" : "auto", flex: 1, minWidth: 0, py: compact ? 0 : 0.5 }}>
        {outputGroups(pictures).map((group) => {
          const first = group[0];
          if (!first) return null;
          const grouped = group.length > 1;
          return (
            <Box key={sourceKey(first)} role={grouped ? "group" : undefined}
              aria-label={grouped ? `Run ${first.runNumber} · Sample ${first.sample}` : undefined}
              sx={{ display: "flex", flex: "none", flexWrap: wrap ? "wrap" : "nowrap", maxWidth: wrap ? "100%" : undefined,
                gap: 0.5, borderRadius: 1, bgcolor: grouped ? "action.hover" : undefined }}>
              {group.map((picture) => (
                <Box key={sourceKey(picture)} sx={{ flex: "none", textAlign: "center" }}>
                  <PictureTile picture={picture} gallery={pictures} compact={compact} />
                  <Caption picture={picture} detailed={!compact} />
                  {after?.(picture)}
                </Box>
              ))}
            </Box>
          );
        })}
        {others.map((output) => (
          <Box key={output.path} sx={{ flex: "none" }}>
            <FileLink path={output.path}/>
          </Box>
        ))}
      </Box>
      {!wrap && more && <IconButton size="small" aria-label={`Scroll ${label.toLowerCase()} right`} onClick={() => scroll(1)}><ChevronRight/></IconButton>}
    </Box>
  );
}

/** A recorded file: a tile for an image, else the link or missing notice. */
function Output({ change, output, run, late }: { change: Change; run: string; late?: boolean; output: { path: string } }) {
  const all = changePictures(change);
  const picture = all.find((item) => item.path === output.path && item.run === run && item.kind === (late ? "late" : "output"));
  if (!picture) return <FileLink path={output.path}/>;
  return <Box>
    <PictureTile picture={picture} gallery={all} compact />
    <Caption picture={picture} detailed />
  </Box>;
}

const judge = (answer: Schema["AnswerView"]) => {
  const method = answer.method;
  const parts = [method?.model, method?.revision].filter(Boolean);
  return parts.length ? parts.join(" ") : "method unknown";
};

/** The answers on one subject, one row per question definition. A question asked but unanswered reads "no answer", never zero. */
export function Answers({ change, kind, id, detailed }: { change: Change; kind: string; id: string; detailed: boolean }) {
  const rows = change.combined.flatMap((entry) => {
    if (entry.scope !== kind) return [];
    const row = entry.subjects.find((item) => item.subject.kind === kind && item.subject.id === id);
    return row ? [{ question: entry.question, row }] : [];
  });
  if (rows.length === 0) return null;
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.25 }}>
      {rows.map(({ question, row }) => {
        const answer = row.answer;
        const retries = row.newer_unavailable ?? [];
        const unit = question.unit ? ` ${question.unit}` : "";
        return (
          <Typography key={question.id} component="div" sx={line}>
            <Box component="span" sx={{ color: "text.secondary" }}>{`${question.text || question.id}: `}</Box>
            {answer ? (
              <>
                <b>{`${show(answer.value)}${unit}`}</b>
                {detailed && <Box component="span" sx={{ ...quiet, ml: 0.75 }}>{`${judge(answer)} · ${when(answer.at)}`}</Box>}
              </>
            ) : retries.length > 0 ? (
              <i>unavailable</i>
            ) : (
              <i>no answer</i>
            )}
            {retries.map((retry) => (
              <Box key={retry.id} component="div" sx={{ ...quiet, pl: 2 }}>
                {`${answer ? "newer attempt " : "attempt "}unavailable — ${retry.unavailable ?? "no reason recorded"} · ${judge(retry)} · ${when(retry.at)}`}
              </Box>
            ))}
          </Typography>
        );
      })}
    </Box>
  );
}

/** The summaries of a change's combined view: each definition, its question and Loam's reduction (empty when it could not be computed). */
export function summaryRows(combined: Schema["Combined"][] | undefined) {
  return (combined ?? []).flatMap((entry, position) =>
    entry.summaries.map((summary) => ({
      id: `${position}-${summary.definition?.id}`,
      comparison: summary.comparison,
      definition: summary.definition,
      question: entry.question,
      result: summary.result ?? {value:null, ...entry.coverage},
      error: summary.error,
    })),
  );
}

export const summaryText = (definition: Schema["Summary"] | undefined, question: Schema["Question"] | undefined) => {
  if (!definition) return "summary";
  const unit = question?.unit ? ` ${question.unit}` : "";
  const predicate = definition.predicate ? ` where ${definition.predicate.op} ${show(definition.predicate.value)}${unit}` : "";
  return `${definition.operation} of ${question?.text ?? definition.question}${predicate}`;
};

/** Counts and fractions are dimensionless. Only the measured threshold retains its unit. */
export function SummaryValue({ row }: { row: ReturnType<typeof summaryRows>[number] }) {
  const { definition, question, result, error } = row;
  if (error) return <Box component="span" sx={{ color: "error.main" }}>not computed: {error}</Box>;
  if (result.value == null) return <>n/a</>;
  const measured = definition.operation === "median" || definition.operation === "range";
  return <b>{show(result.value)}{measured && question?.unit ? ` ${question.unit}` : ""}</b>;
}

export const coverage = (result: Schema["Coverage"]) => `${result.available} of ${result.total} available${result.missing ? ` · ${result.missing} missing` : ""}`;

const answered = (result: Schema["Coverage"]) => `${result.available} of ${result.total} answered`;

const head = { ...quiet, textAlign: "left", fontWeight: 600, pr: 1.5, pb: 0.25 } as const;
const column = { ...line, verticalAlign: "top", pr: 1.5, py: 0.25 } as const;

/**
 * Summary results as aligned columns: the criterion with its operation, the value, how many subjects answered and how many
 * are missing. A value that could not be computed keeps its error. No answer is ever shown as zero.
 */
export function Summaries({ results }: { results: Schema["Combined"][] | undefined }) {
  const rows = summaryRows(results);
  if (rows.length === 0) return null;
  return (
    <Box component="table" aria-label="Measurements" sx={{ borderCollapse: "collapse", width: "100%" }}>
      <thead>
        <tr>
          <Box component="th" scope="col" sx={head}>Criterion and operation</Box>
          <Box component="th" scope="col" sx={head}>Result</Box>
          <Box component="th" scope="col" sx={head}>Answered</Box>
          <Box component="th" scope="col" sx={head}>Missing</Box>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.id}>
            <Box component="td" sx={{ ...column, color: "text.secondary" }}>{summaryText(row.definition, row.question)}</Box>
            <Box component="td" sx={column}><SummaryValue row={row} /></Box>
            <Box component="td" sx={column}>{answered(row.result)}</Box>
            <Box component="td" sx={column}>{row.result.missing ? `${row.result.missing} missing` : "none missing"}</Box>
          </tr>
        ))}
      </tbody>
    </Box>
  );
}

export const inputsText = (inputs: Schema["RunView"]["effective_inputs"]) =>
  Object.entries(inputs ?? {}).map(([name, value]) =>
    `${name} · ${[value].flat().map(ref => ref.path).join(", ")}`).join(" · ") || "none";

const seeds = (submitted: Record<string, string> | undefined): string[] =>
  Object.entries(submitted ?? {}).map(([path, value]) => `${path} ${value}`);

/** One run: counts, then each sample with its files, answers and failure, then files that appeared without being recorded. */
export function RunEvidence({ change, run, detailed = true }: { change: Change; run: Schema["RunView"]; detailed?: boolean }) {
  const samples = run.samples ?? [];
  const outputs = run.outputs ?? [];
  const completed = samples.filter((sample) => sample.outcome === "completed").length;
  const late: string[] = run.late_files ?? [];
  const runAnswers = <Answers change={change} kind="run" id={run.id} detailed={detailed} />;
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.75 }} aria-label={`Run ${run.id}`}>
      <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap" }}>
        <Typography sx={{ ...line, fontWeight: 600 }}>{`${run.origin === "construction" ? "Initial run" : "Execution"} ${run.id}`}</Typography>
        <Chip size="small" color={outcomeColor(run.outcome)} label={outcomeLabel(run)} variant="outlined" />
        <Typography sx={quiet}>{`requested ${run.requested ?? "?"} · ${completed} sample${completed === 1 ? "" : "s"} completed · ${outputs.length} file${outputs.length === 1 ? "" : "s"}`}</Typography>
      </Box>
      <details><summary>Inputs and run settings</summary>
        <Typography sx={{ ...quiet, overflowWrap: "anywhere" }}>Inputs · {inputsText(run.effective_inputs)}</Typography>
        <Box component="pre" sx={{...mono,whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{JSON.stringify({requested:run.requested,accepted_at:run.accepted_at,inputs:run.inputs,settings:run.settings},null,2)}</Box>
      </details>
      {run.phase && !run.outcome && <Typography sx={quiet}>{`Phase: ${run.phase}`}</Typography>}
      {run.queued && <Typography sx={quiet}>Queued: accepted but not yet started.</Typography>}
      {run.limitation && <Typography sx={quiet}>{`Limitation: ${run.limitation}`}</Typography>}
      <Usage items={run.usage} />
      <Diagnostics items={(run.diagnostics ?? []).filter((item) => !("subject" in item && item.subject))} />
      {runAnswers}
      {samples.map((sample) => {
        const files = outputs.filter((output) => output.sample === sample.id);
        const failures = <Diagnostics items={run.diagnostics} subject={sample.id} />;
        return (
          <Box key={sample.id} sx={{ pl: 1.5, borderLeft: 2, borderColor: "divider", display: "flex", flexDirection: "column", gap: 0.5 }}>
            <Typography sx={line}>
              {`Sample ${sample.number} · ${sample.outcome ?? "unfinished"}`}
              {sample.outcome === "failed" && files.length === 0 ? " · failed, no file" : ""}
              {sample.outcome === "completed" && files.length === 0 ? " · completed, no file recorded" : ""}
              {seeds(sample.submitted_seeds).length > 0 ? ` · ${seeds(sample.submitted_seeds).join(", ")}` : ""}
            </Typography>
            {failures}
            {files.length > 0 && (
              <Box sx={{ display: "flex", flexWrap: "wrap", gap: 1 }}>
                {files.map((output) => (
                  <Box key={output.id} sx={{ display: "flex", flexDirection: "column", gap: 0.25 }}>
                    <Output change={change} run={run.id} output={output} />
                    <Answers change={change} kind="output" id={output.id} detailed={detailed} />
                  </Box>
                ))}
              </Box>
            )}
            <Answers change={change} kind="sample" id={sample.id} detailed={detailed} />
          </Box>
        );
      })}
      {outputs.some((output) => !samples.some((sample) => sample.id === output.sample)) && (
        <Box sx={{ display: "flex", flexWrap: "wrap", gap: 1 }}>
          {outputs
            .filter((output) => !samples.some((sample) => sample.id === output.sample))
            .map((output) => (
              <Output key={output.id} change={change} run={run.id} output={output} />
            ))}
        </Box>
      )}
      {late.length > 0 && (
        <Box>
          <Typography sx={label}>Files not yet recorded</Typography>
          <Typography sx={quiet}>These appeared in the run's output folder. They belong to no sample and have no answers.</Typography>
          <Box sx={{ display: "flex", flexWrap: "wrap", gap: 1, mt: 0.5 }}>
            {late.map((path) => (
              <Output key={path} change={change} run={run.id} late output={{ path }} />
            ))}
          </Box>
        </Box>
      )}
      {detailed && (
        <Typography sx={quiet}>{[run.accepted_at && `accepted ${when(run.accepted_at)}`, run.started_at && `started ${when(run.started_at)}`, run.ended_at && `ended ${when(run.ended_at)}`].filter(Boolean).join(" · ")}</Typography>
      )}
    </Box>
  );
}
