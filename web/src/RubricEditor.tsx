import { Box, Button, Checkbox, FormControlLabel, MenuItem, TextField, Typography } from "@mui/material";
import { useRef, useState } from "react";
import { stable } from "./RunEvidence";
import { type Json, type Schema, type Change, useFileUrl, upload } from "./studio";
import { type FieldError, asList, asRecord, messagesFor, str } from "./EditFields";
import { quiet } from "./theme";

type Props = {
  project?: string;
  rubric: Json; methods?: Method[]; changes?: Change[];
  /** Questions and summaries that may be added to but never changed or removed. */
  inherited?: Schema["DraftRubric"];
  disabled: boolean;
  onChange: (rubric: Json) => void;
  errors: FieldError[];
  /** Field prefix of this rubric in the request. */
  prefix?: string;
};

const OPS: [string, string][] = [
  ["lt", "<"],
  ["le", "≤"],
  ["gt", ">"],
  ["ge", "≥"],
  ["eq", "="],
  ["ne", "≠"],
];

const isNumeric = (type: unknown) => type === "integer" || type === "number";
const num = (value: unknown): string => (typeof value === "number" ? String(value) : "");
/** A blank box means no bound. */
const parse = (text: string): number | null => (text.trim() === "" || Number.isNaN(Number(text)) ? null : Number(text));
const operationsFor = (type: unknown): string[] => (isNumeric(type) ? ["count", "median", "range", "fraction"] : ["count", "fraction"]);

function fractionDefault(type: unknown) {
  if (isNumeric(type)) return { op: "ge", value: 0 };
  return { op: "eq", value: type === "boolean" ? true : "" };
}

function freshId(prefix: string, taken: string[]): string {
  let n = taken.length + 1;
  while (taken.includes(`${prefix}${n}`)) n += 1;
  return `${prefix}${n}`;
}

/** Drops summaries whose question is gone and resets operations the question's type no longer allows. */
export function normalize(questions: Json[], summaries: Json[]): Json {
  const kept = summaries
    .filter((summary) => questions.some((q) => q.id === summary.question))
    .map((summary) => {
      const type = questions.find((q) => q.id === summary.question)?.type;
      if (summary.operation === "fraction") {
        const predicate = asRecord(summary.predicate);
        const fallback = fractionDefault(type);
        if (typeof predicate.value !== typeof fallback.value) return { ...summary, predicate: fallback };
        if (!isNumeric(type) && predicate.op !== "eq" && predicate.op !== "ne") {
          return { ...summary, predicate: { ...predicate, op: "eq" } };
        }
      }
      if (operationsFor(type).includes(str(summary.operation))) return summary;
      const rest = {...summary}; delete rest.predicate;
      return { ...rest, operation: "count" };
    });
  return { questions, summaries: kept };
}

function Value({ type, value, disabled, onChange }: { type: unknown; value: unknown; disabled: boolean; onChange: (value: unknown) => void }) {
  const common = { size: "small" as const, label: "Value", disabled, sx: { width: 140 } };
  if (type === "boolean") {
    return (
      <TextField select {...common} value={typeof value === "boolean" ? String(value) : ""} onChange={(event) => onChange(event.target.value === "true")}>
        <MenuItem value="true">true</MenuItem>
        <MenuItem value="false">false</MenuItem>
      </TextField>
    );
  }
  if (isNumeric(type)) return <TextField {...common} type="number" value={num(value)} onChange={(event) => onChange(parse(event.target.value) ?? 0)} />;
  return <TextField {...common} value={str(value)} onChange={(event) => onChange(event.target.value)} />;
}

type Method = Schema["CatalogMethod"];
type Parameter = Schema["MethodParameter"];
type Group = { method: Method; values: Json; selected: Map<string, Json[]> };
const fields = new Set(["text", "choices", "min", "max"]);
const title = (name: string) => name.charAt(0).toUpperCase() + name.slice(1).replaceAll("_", " ");
const row = { display: "flex", flexWrap: "wrap", gap: 1, alignItems: "center" } as const;
const column = { display: "flex", flexDirection: "column", gap: 1 } as const;

function groupsOf(methods: Method[], questions: Json[]) {
  const groups = new Map<string, Group>();
  const unknown: Json[] = [];
  for (const q of questions) {
    let found = false;
    for (const method of methods) {
      const output = method.outputs.find(o => o.method === q.method && (o.measurement ?? null) === (q.measurement ?? null)
        && (o.measurement || (o.type === q.type && method.parameters.some(p => p.name === "choices") === Boolean(asList(q.choices).length))));
      if (!output) continue;
      const values: Json = { ...asRecord(q.parameters) };
      for (const p of method.parameters) {
        const value = (fields.has(p.name) ? q[p.name] : values[p.name]) ?? p.default;
        if (value != null) values[p.name] = value;
      }
      // During typing two predicates may temporarily be identical. A method instance
      // only offers each output once, so a second copy stays independently editable.
      const definition = stable([method.name, values]);
      let key = definition;
      let copy = 0;
      while (groups.get(key)?.selected.has(output.id)) key = definition + ++copy;
      const group = groups.get(key) ?? { method, values, selected: new Map<string, Json[]>() };
      group.selected.set(output.id, [...(group.selected.get(output.id) ?? []), q]);
      groups.set(key, group);
      found = true;
      break;
    }
    if (!found) unknown.push(q);
  }
  return { groups: [...groups.values()], unknown };
}

function applyParameters(q: Json, values: Json) {
  const parameters: Json = {};
  const next: Json = { ...q, parameters };
  for (const [key, value] of Object.entries(values)) {
    if (value != null) (fields.has(key) ? next : parameters)[key] = value;
    else if (fields.has(key)) delete next[key];
  }
  return next;
}

function Reference({ project, value, changes, disabled, onChange }: {
  project?: string; value: unknown; changes: Change[]; disabled: boolean; onChange: (value: unknown) => void;
}) {
  const fileUrl = useFileUrl();
  const path = str(asRecord(value).path) || str(value);
  const latest = useRef(0);
  const [uploaded, setUploaded] = useState("");
  const [error, setError] = useState("");
  const outputs = changes.flatMap(c => c.runs.flatMap(r => r.outputs ?? []).filter(o => o.media_type?.startsWith("image/")));
  const select = (next: string) => onChange(next ? { location: next.startsWith("/") ? "external" : "project", path: next } : null);
  return <Box sx={column}>
    <Box sx={row}>
      {path && <a href={fileUrl(path)} target="_blank" rel="noreferrer"><img alt="Reference" src={fileUrl(path, "still")} width={72} /></a>}
      <TextField select size="small" label="Reference image" disabled={disabled} sx={{ minWidth: 175, maxWidth: "100%" }}
        value={path} onChange={e => select(e.target.value)}>
        <MenuItem value="">None</MenuItem>
        {[...new Set([path, uploaded, ...outputs.map(o => o.path)].filter(Boolean))].map(p =>
          <MenuItem key={p} value={p} title={p}>{p.split("/").at(-1)}</MenuItem>)}
      </TextField>
      <Button component="label" disabled={disabled}>Upload reference
        <input hidden type="file" accept="image/*" disabled={disabled} onChange={async e => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (!file) return;
          const attempt = ++latest.current;
          setError("");
          try {
            const result = await upload(file, project);
            if (attempt !== latest.current) return;
            if (result.media?.issue || result.media?.kind !== "image") throw new Error("Choose a verified still image.");
            setUploaded(result.path);
          } catch (err) { if (attempt === latest.current) setError(String(err)); }
        }} />
      </Button>
    </Box>
    {uploaded && uploaded !== path && <Button disabled={disabled} onClick={() => select(uploaded)}>Use {uploaded.split("/").at(-1)}</Button>}
    {error && <Typography color="error">{error}</Typography>}
  </Box>;
}

function ParameterField({ project, spec, value, changes, disabled, onChange }: {
  project?: string; spec: Parameter; value: unknown; changes: Change[]; disabled: boolean; onChange: (value: unknown) => void;
}) {
  const common = { label: title(spec.name), required: spec.required, size: "small" as const, disabled };
  if (spec.type === "reference") return <Reference key={project} {...{ project, value, changes, disabled, onChange }} />;
  if (spec.type === "boolean") return <FormControlLabel label={common.label} control={<Checkbox disabled={disabled} checked={value === true} onChange={e => onChange(e.target.checked)} />} />;
  if (spec.type === "choices") return <TextField {...common} multiline helperText="One choice per line" value={asList(value).join("\n")} onChange={e => onChange(e.target.value.split("\n"))} />;
  if (isNumeric(spec.type)) return <TextField {...common} type="number" value={num(value)} onChange={e => onChange(parse(e.target.value) ?? spec.default)} />;
  return <TextField {...common} multiline value={str(value)} onChange={e => onChange(e.target.value)} />;
}

/** Groups are derived anew on each render. The draft only ever contains flat questions and summaries. */
export function RubricEditor({ project, methods = [], changes = [], rubric, inherited, disabled, onChange, errors, prefix = "rubric" }: Props) {
  const ids = (items: unknown) => new Set(asList(items).map((item) => str(asRecord(item).id)));
  const lockedQuestions = ids(inherited?.questions);
  const lockedSummaries = ids(inherited?.summaries);
  const questions = asList(rubric.questions).map(asRecord);
  const summaries = asList(rubric.summaries).map(asRecord);
  const { groups, unknown } = groupsOf(methods, questions);
  const [picker, setPicker] = useState("");
  const [newCheck, setNewCheck] = useState("");
  const pending = methods.find(m => m.name === picker);
  const emit = (qs: Json[], ss: Json[]) => onChange(normalize(qs, ss));
  const add = (method: Method, output: Schema["Question"], values: Json) => {
    const id = freshId("q", questions.map(q => str(q.id)));
    emit([...questions, applyParameters({ ...output, id, scope: method.scope }, values)], summaries);
    setNewCheck(id);
    setPicker("");
  };
  const choose = (name: string) => {
    const method = methods.find(m => m.name === name);
    const first = method?.outputs[0];
    if (!method || !first || method.outputs.length > 1) return setPicker(name);
    const defaults: Json = {};
    for (const p of method.parameters) defaults[p.name] = p.default ?? (p.type === "choices" ? [""] : undefined);
    add(method, first, defaults);
  };
  const remove = (q: Json) => emit(questions.filter(item => item !== q), summaries);
  const renderQuestion = (q: Json, removable: boolean) => (
    <Box key={str(q.id)} data-field={`${prefix}.questions.${questions.indexOf(q)}`} sx={{ ...column, pl: 2 }}>
      <Box sx={row}>
        <Typography sx={quiet}>{[q.id, q.scope, q.type, q.unit].filter(Boolean).join(" · ")}</Typography>
        {lockedQuestions.has(str(q.id)) && <Typography sx={quiet}>Inherited · protected</Typography>}
        <Button size="small" disabled={disabled} onClick={() => emit(questions, [...summaries, {
          id: freshId("s", summaries.map(s => str(s.id))), question: q.id, operation: "count",
        }])}>Add summary</Button>
        {removable && !lockedQuestions.has(str(q.id)) && <Button disabled={disabled} onClick={() => remove(q)}>Remove question {str(q.id)}</Button>}
      </Box>
      {summaries.filter(s => s.question === q.id).map(s => {
        const predicate = asRecord(s.predicate);
        const patch = (update: Json) => emit(questions, summaries.map(item => item === s ? { ...s, ...update } : item));
        const fixed = disabled || lockedSummaries.has(str(s.id));
        return <Box key={str(s.id)} aria-label={`Summary ${str(s.id)}`} data-field={`${prefix}.summaries.${summaries.indexOf(s)}`} component="section" sx={row}>
          <Typography sx={quiet}>{str(s.id)}{lockedSummaries.has(str(s.id)) && " · Inherited · protected"}</Typography>
          <TextField select size="small" label="Operation" disabled={fixed} sx={{ width: 130 }} value={str(s.operation)}
            onChange={e => {
              const next: Json = { ...s, operation: e.target.value };
              delete next.predicate;
              emit(questions, summaries.map(item => item === s ? next : item));
            }}>
            {operationsFor(q.type).map(op => <MenuItem key={op} value={op}>{op}</MenuItem>)}
          </TextField>
          {s.operation === "fraction" && <>
            <TextField select size="small" label="Comparator" disabled={fixed} sx={{ width: 125 }}
              value={str(predicate.op) || fractionDefault(q.type).op} onChange={e => patch({ predicate: { ...predicate, op: e.target.value } })}>
              {OPS.filter(([op]) => isNumeric(q.type) || op === "eq" || op === "ne").map(([value, label]) =>
                <MenuItem key={value} value={value}>{label}</MenuItem>)}
            </TextField>
            <Value type={q.type} value={predicate.value ?? fractionDefault(q.type).value} disabled={fixed} onChange={value => patch({ predicate: { ...predicate, value } })} />
          </>}
          <Button disabled={fixed} onClick={() => emit(questions, summaries.filter(item => item !== s))}>Remove summary {str(s.id)}</Button>
        </Box>;
      })}
    </Box>
  );
  return <Box sx={column}>
    {groups.map(({ method, values, selected }) => {
      const members = [...selected.values()].flat();
      const fixed = members.some((q) => lockedQuestions.has(str(q.id)));
      return <Box component="section" aria-label={title(method.name)} key={str(members[0]?.id)}
        sx={{ ...column, border: 1, borderColor: "divider", borderRadius: 1, p: 1.5 }}>
        <details open={members.some(q => q.id === newCheck) || undefined}>
          <Box component="summary" sx={{cursor:"pointer", overflowWrap:"anywhere"}}>
            {str(members[0]?.text) || title(method.name)} · {members.map(q => [q.measurement || q.type, q.unit].filter(Boolean).join(" ")).join(", ")}
            {fixed && " · Inherited"}
          </Box>
          <Box sx={{...column, mt:1}}>
            <Typography sx={quiet}>{title(method.name)} · per {method.scope} · {method.description} · {method.evidence}</Typography>
            {method.parameters.map(p => <ParameterField project={project} key={p.name} spec={p} value={values[p.name]} changes={changes} disabled={disabled || fixed}
              onChange={value => emit(questions.map(q => members.includes(q) ? applyParameters(q, { ...values, [p.name]: value }) : q), summaries)} />)}
            {method.outputs.map(output => {
              const matches = selected.get(output.id) ?? [];
              return <Box key={output.id}>
                <FormControlLabel label={title(output.id)} control={<Checkbox disabled={disabled || matches.some((q) => lockedQuestions.has(str(q.id)))} checked={matches.length > 0}
                  onChange={() => matches.length ? emit(questions.filter(q => !matches.includes(q)), summaries) : add(method, output, values)} />} />
                {matches.map(q => renderQuestion(q, matches.length > 1))}
              </Box>;
            })}
          </Box>
        </details>
      </Box>;
    })}
    {unknown.map(q => <Box component="details" key={str(q.id)} sx={{overflowWrap:"anywhere", py:0.75}}>
      <Box component="summary" sx={{cursor:"pointer"}}>
        {str(q.text) || str(q.measurement) || str(q.id)} · Method unavailable
        {lockedQuestions.has(str(q.id)) && " · Inherited"}
      </Box>
      <details>
        <summary>View definition</summary>
        <Typography sx={quiet}>{stable(q)}</Typography>
      </details>
      {renderQuestion(q, true)}
    </Box>)}
    <TextField select size="small" label="Add method" disabled={disabled || !methods.length} value={picker} onChange={e => choose(e.target.value)}>
      {methods.map(m => <MenuItem key={m.name} value={m.name}
        disabled={!m.parameters.length && groups.some(g => g.method === m)}>{title(m.name)}</MenuItem>)}
    </TextField>
    {!methods.length && <Typography sx={quiet}>Method catalog unavailable.</Typography>}
    {pending?.outputs.map(o => <FormControlLabel key={o.id} label={title(o.id)} control={<Checkbox checked={false} disabled={disabled} onChange={() => add(pending, o, {})} />} />)}
    {messagesFor(errors, prefix).length > 0 && errors.filter(e => e.field.startsWith(prefix)).map(e =>
      <Typography key={e.field + e.message} color="error">{e.field} · {e.message}</Typography>)}
  </Box>;
}
