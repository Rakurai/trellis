import { Box, Chip, Link, Typography } from "@mui/material";
import { useState } from "react";
import { fileUrl, type Change, type Json } from "./studio";
import { mono, quiet, sectionLabel } from "./theme";

/** Evidence display for runs, samples, files and answers. Everything shown is what Loam recorded; nothing is ranked or judged. */

export const stable = (value: unknown): string => {
  if (Array.isArray(value)) return `[${value.map(stable).join(",")}]`;
  if (value !== null && typeof value === "object") {
    const record = value as Json;
    return `{${Object.keys(record)
      .sort()
      .map((key) => `${JSON.stringify(key)}:${stable(record[key])}`)
      .join(",")}}`;
  }
  return JSON.stringify(value ?? null);
};

/** A question's definition with its local id removed, which is what Loam compares. */
export const questionKey = (question: Json | undefined): string => {
  if (!question) return "?";
  const rest: Json = { ...question };
  delete rest.id;
  return stable(rest);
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

export const outcomeLabel = (record: Json): string => {
  if (record.outcome) return String(record.outcome);
  return record.ended_at ? "ended" : record.started_at ? "unfinished" : "accepted";
};

const label = { ...sectionLabel, mb: 0.5 } as const;
const line = { fontSize: 13, overflowWrap: "anywhere" } as const;

export function Diagnostics({ items, subject }: { items: Json[] | undefined; subject?: string }) {
  const shown = (items ?? []).filter((item) => subject === undefined || item.subject === subject);
  if (shown.length === 0) return null;
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.25 }}>
      {shown.map((item, position) => (
        <Typography key={position} sx={{ ...line, color: "error.main" }}>
          {item.run ? `Cause recorded on run ${item.run}` : `${item.category ?? "other"}: ${item.message ?? ""}`}
          {item.subject && subject === undefined ? ` (${item.subject})` : ""}
        </Typography>
      ))}
    </Box>
  );
}

/** One recorded output: an image when it is one, else a link. A file that cannot be loaded is reported as missing, not dropped. */
export function OutputFile({ output, size = 96 }: { output: Json; size?: number }) {
  const [missing, setMissing] = useState(false);
  const path = String(output.path ?? "");
  const name = path.split("/").pop() || path;
  const image = String(output.media_type ?? "").startsWith("image/");
  if (missing)
    return (
      <Typography sx={{ ...quiet, ...mono, width: size, overflowWrap: "anywhere" }} title={path}>{`${name} · file missing`}</Typography>
    );
  if (!image)
    return (
      <Link href={fileUrl(path)} target="_blank" rel="noreferrer" sx={{ ...line, ...mono }}>
        {name}
      </Link>
    );
  return (
    <Link href={fileUrl(path)} target="_blank" rel="noreferrer" title={path}>
      <Box
        component="img"
        src={fileUrl(path)}
        alt={name}
        loading="lazy"
        onError={() => setMissing(true)}
        sx={{ width: size, height: size, objectFit: "cover", borderRadius: 1, border: "1px solid #2A2E35", display: "block", bgcolor: "#101114" }}
      />
    </Link>
  );
}

/** The recorded outputs of every run on a change, as thumbnails, for the compact card. */
export function Thumbnails({ change, max = 6 }: { change: Change; max?: number }) {
  const outputs: Json[] = change.runs.flatMap((run) => run.outputs ?? []);
  if (outputs.length === 0) return null;
  return (
    <Box sx={{ display: "flex", flexWrap: "wrap", gap: 0.75, alignItems: "center" }}>
      {outputs.slice(0, max).map((output) => (
        <OutputFile key={output.id} output={output} size={72} />
      ))}
      {outputs.length > max && <Typography sx={quiet}>{`+${outputs.length - max} more`}</Typography>}
    </Box>
  );
}

type Entry = { answer: Json; question: Json | undefined };

/** Every answer on a subject, with the question definition its own observation asked. */
export function answersFor(observations: Json[], kind: string, id: string): Entry[] {
  const found: Entry[] = [];
  for (const observation of observations) {
    const questions: Json[] = observation.rubric?.questions ?? [];
    for (const answer of observation.answers ?? []) {
      if (answer.subject?.kind === kind && answer.subject?.id === id)
        found.push({ answer, question: questions.find((question) => question.id === answer.question) });
    }
  }
  return found;
}

const available = (entry: Entry) => entry.answer.value !== null && entry.answer.value !== undefined && !entry.answer.unavailable;

/** The latest available answer: greatest time, then greatest answer id. A later unavailable answer never hides it. */
const latest = (entries: Entry[]): Entry | undefined =>
  entries
    .filter(available)
    .sort((a, b) => String(b.answer.at).localeCompare(String(a.answer.at)) || String(b.answer.id).localeCompare(String(a.answer.id)))[0];

const judge = (answer: Json) => {
  const method: Json = answer.method ?? {};
  const parts = [method.model, method.revision].filter(Boolean);
  return parts.length ? parts.join(" ") : "method unknown";
};

/** The answers on one subject, one row per question definition. A question asked but unanswered reads "no answer", never zero. */
export function Answers({ change, kind, id, detailed }: { change: Change; kind: string; id: string; detailed: boolean }) {
  const entries = answersFor(change.observations, kind, id);
  const asked: Json[] = (change.rubric?.questions ?? []).filter((question: Json) => question.scope === kind);
  const keys = new Map<string, { question: Json | undefined; entries: Entry[] }>();
  for (const question of asked) keys.set(questionKey(question), { question, entries: [] });
  for (const entry of entries) {
    const key = questionKey(entry.question) === "?" ? `id:${entry.answer.question}` : questionKey(entry.question);
    const slot = keys.get(key) ?? { question: entry.question, entries: [] };
    slot.entries.push(entry);
    keys.set(key, slot);
  }
  if (keys.size === 0) return null;
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.25 }}>
      {[...keys.entries()].map(([key, slot]) => {
        const current = latest(slot.entries);
        const unavailable = slot.entries.filter((entry) => !available(entry));
        const text = slot.question?.text ?? slot.entries[0]?.answer.question ?? "question";
        const unit = slot.question?.unit ? ` ${slot.question.unit}` : "";
        const others = slot.entries.length - (current ? 1 : 0);
        return (
          <Typography key={key} sx={line}>
            <Box component="span" sx={{ color: "text.secondary" }}>{`${text}: `}</Box>
            {current ? (
              <>
                <b>{`${show(current.answer.value)}${unit}`}</b>
                {detailed && <Box component="span" sx={{ ...quiet, ml: 0.75 }}>{`${judge(current.answer)} · ${when(current.answer.at)}`}</Box>}
              </>
            ) : unavailable.length > 0 ? (
              <i>{`unavailable — ${unavailable[unavailable.length - 1]?.answer.unavailable ?? ""}`}</i>
            ) : (
              <i>no answer</i>
            )}
            {detailed && current && others > 0 && (
              <Box component="span" sx={{ ...quiet, ml: 0.75 }}>{`(${others} other answer${others === 1 ? "" : "s"} kept)`}</Box>
            )}
            {detailed &&
              slot.entries
                .filter((entry) => entry !== current)
                .map((entry) => (
                  <Box key={entry.answer.id} component="div" sx={{ ...quiet, pl: 2 }}>
                    {`${entry.answer.unavailable ? `unavailable — ${entry.answer.unavailable}` : show(entry.answer.value)} · ${judge(entry.answer)} · ${when(entry.answer.at)}`}
                  </Box>
                ))}
          </Typography>
        );
      })}
    </Box>
  );
}

/** What a summary result looks like once normalised: its definition from the rubric, plus Loam's reduction. */
export function summaryRows(results: Json[] | undefined, rubric: Json | undefined) {
  return (results ?? []).flatMap(group => {
    if (!Array.isArray(group.summaries)) return [group];
    return group.summaries.map((entry:Json)=>({summary:entry.definition,question:group.question,...entry.result}));
  }).map((result:Json) => {
    const id = result.summary?.id ?? result.summary_id ?? result.id;
    const definition: Json | undefined =
      (typeof result.summary === "object" && result.summary) || (rubric?.summaries ?? []).find((summary: Json) => summary.id === id);
    const question: Json | undefined = result.question ?? (rubric?.questions ?? []).find((item: Json) => item.id === definition?.question);
    return { id: String(id ?? "?"), definition, question, result };
  });
}

export const summaryText = (definition: Json | undefined, question: Json | undefined) => {
  if (!definition) return "summary";
  const predicate = definition.predicate ? ` where ${definition.predicate.op} ${show(definition.predicate.value)}` : "";
  return `${definition.operation} of ${question?.text ?? definition.question}${predicate}`;
};

export const coverage = (result: Json) => `${result.available ?? 0} of ${result.total ?? 0} available${result.missing ? ` · ${result.missing} missing` : ""}`;

/** Summary results as lines: the value, how many subjects it covers and the reduction asked for. */
export function Summaries({ results, rubric }: { results: Json[] | undefined; rubric: Json | undefined }) {
  const rows = summaryRows(results, rubric);
  if (rows.length === 0) return null;
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.25 }}>
      {rows.map(({ id, definition, question, result }) => (
        <Typography key={id} sx={line}>
          <b>{result.value === null || result.value === undefined ? "n/a" : `${show(result.value)}${question?.unit ? ` ${question.unit}` : ""}`}</b>
          <Box component="span" sx={{ color: "text.secondary", ml: 0.75 }}>{`${summaryText(definition, question)} · ${coverage(result)}`}</Box>
        </Typography>
      ))}
    </Box>
  );
}

const seeds = (submitted: Json | undefined): string[] => {
  if (!submitted) return [];
  const found: string[] = [];
  const walk = (value: unknown, path: string) => {
    if (value && typeof value === "object") {
      for (const [key, inner] of Object.entries(value as Json)) walk(inner, path ? `${path}.${key}` : key);
    } else if (/seed/i.test(path)) found.push(`${path} ${show(value)}`);
  };
  walk(submitted, "");
  return found;
};

/** One run: counts, then each sample with its files, answers and failure, then files that appeared without being recorded. */
export function RunEvidence({ change, run, detailed = true }: { change: Change; run: Json; detailed?: boolean }) {
  const samples: Json[] = run.samples ?? [];
  const outputs: Json[] = run.outputs ?? [];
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
      <details><summary>Run request and settings</summary>
        <Box component="pre" sx={{...mono,whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{JSON.stringify({requested:run.requested,accepted_at:run.accepted_at,inputs:run.inputs,settings:run.settings},null,2)}</Box>
      </details>
      {run.phase && !run.outcome && <Typography sx={quiet}>{`Phase: ${run.phase}`}</Typography>}
      {run.limitation && <Typography sx={quiet}>{`Limitation: ${run.limitation}`}</Typography>}
      <Diagnostics items={(run.diagnostics ?? []).filter((item: Json) => !item.subject)} />
      {runAnswers}
      {samples.map((sample) => {
        const files = outputs.filter((output) => output.sample === sample.id);
        const failures = <Diagnostics items={run.diagnostics} subject={sample.id} />;
        return (
          <Box key={sample.id} sx={{ pl: 1.5, borderLeft: "2px solid #2A2E35", display: "flex", flexDirection: "column", gap: 0.5 }}>
            <Typography sx={line}>
              {`Sample ${sample.number} · ${sample.outcome ?? "unfinished"}`}
              {sample.outcome === "failed" && files.length === 0 ? " · failed, no file" : ""}
              {sample.outcome === "completed" && files.length === 0 ? " · completed, no file recorded" : ""}
              {seeds(sample.submitted).length > 0 ? ` · ${seeds(sample.submitted).join(", ")}` : ""}
            </Typography>
            {failures}
            {files.length > 0 && (
              <Box sx={{ display: "flex", flexWrap: "wrap", gap: 1 }}>
                {files.map((output) => (
                  <Box key={output.id} sx={{ display: "flex", flexDirection: "column", gap: 0.25 }}>
                    <OutputFile output={output} size={detailed ? 140 : 80} />
                    <Answers change={change} kind="output" id={output.id} detailed={detailed} />
                  </Box>
                ))}
              </Box>
            )}
            <Answers change={change} kind="sample" id={sample.id} detailed={detailed} />
            {detailed && sample.submitted && Object.keys(sample.submitted).length > 0 && (
              <Typography sx={{ ...quiet, ...mono, whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{JSON.stringify(sample.submitted)}</Typography>
            )}
          </Box>
        );
      })}
      {outputs.some((output) => !samples.some((sample) => sample.id === output.sample)) && (
        <Box sx={{ display: "flex", flexWrap: "wrap", gap: 1 }}>
          {outputs
            .filter((output) => !samples.some((sample) => sample.id === output.sample))
            .map((output) => (
              <OutputFile key={output.id} output={output} size={96} />
            ))}
        </Box>
      )}
      {late.length > 0 && (
        <Box>
          <Typography sx={label}>Files not yet recorded</Typography>
          <Typography sx={quiet}>These appeared in the run's output folder. They belong to no sample and have no answers.</Typography>
          <Box sx={{ display: "flex", flexWrap: "wrap", gap: 1, mt: 0.5 }}>
            {late.map((path) => (
              <OutputFile key={path} output={{ path, media_type: /\.(png|jpe?g|webp|gif)$/i.test(path) ? "image/*" : "" }} size={96} />
            ))}
          </Box>
        </Box>
      )}
      {detailed && (run.summaries ?? []).length > 0 && (
        <Box>
          <Typography sx={label}>This run's summaries</Typography>
          <Summaries results={run.summaries} rubric={change.rubric} />
        </Box>
      )}
      {detailed && (
        <Typography sx={quiet}>{[run.accepted_at && `accepted ${when(run.accepted_at)}`, run.started_at && `started ${when(run.started_at)}`, run.ended_at && `ended ${when(run.ended_at)}`].filter(Boolean).join(" · ")}</Typography>
      )}
    </Box>
  );
}
