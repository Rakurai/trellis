import { Box, Button, MenuItem, TextField, Typography } from "@mui/material";
import { quiet } from "./theme";

type Row = Record<string, unknown>;
type FieldError = { field: string; message: string };

type Props = {
  rowKinds: unknown[];
  questions: Row[];
  summaries: Row[];
  disabled: boolean;
  onChange: (questions: Row[], summaries: Row[]) => void;
  errors: FieldError[];
};

const COMPARATORS: [string, string][] = [
  ["lt", "<"],
  ["le", "≤"],
  ["gt", ">"],
  ["ge", "≥"],
  ["eq", "="],
  ["ne", "≠"],
];

const isNumeric = (type: unknown) => type === "integer" || type === "float";
const str = (value: unknown): string => (typeof value === "string" ? value : "");
const rec = (value: unknown): Row => (value !== null && typeof value === "object" && !Array.isArray(value) ? (value as Row) : {});
const num = (value: unknown): string => (typeof value === "number" ? String(value) : "");
/** A blank box means no bound; otherwise the number typed. */
const parse = (text: string): number | null => (text.trim() === "" || Number.isNaN(Number(text)) ? null : Number(text));

/** The next ID of the form prefix1, prefix2, … not yet taken. */
function freshId(prefix: string, taken: string[]): string {
  let n = taken.length + 1;
  while (taken.includes(`${prefix}${n}`)) n += 1;
  return `${prefix}${n}`;
}

/** Operations a summary can take on a question of this type; the rest need numbers. */
const operationsFor = (type: unknown): string[] => (isNumeric(type) ? ["count", "median", "range", "fraction"] : ["count", "fraction"]);

/** Whether the kind composes its question text from an operator-supplied parameter. */
const hasText = (kind: Row | undefined): boolean => Array.isArray(kind?.parameters) && (kind.parameters as Row[]).length > 0;

/** The row's own settings with the kind's fixed attributes: what a new question of the kind starts as. */
function questionOf(kind: Row, id: string): Row {
  const question: Row = {
    question_id: id,
    text: hasText(kind) ? "" : str(kind.label),
    answer_type: kind.answer_type,
    source: kind.source,
    subject_scope: kind.subject_scope,
    kind_id: kind.kind_id,
  };
  for (const key of ["measurement", "units", "bounds", "allowed_values"]) {
    if (kind[key] !== undefined && kind[key] !== null) question[key] = kind[key];
  }
  return question;
}

function Threshold({ type, value, disabled, onChange, error }: { type: unknown; value: unknown; disabled: boolean; onChange: (value: unknown) => void; error?: string }) {
  const common = { size: "small" as const, label: "Threshold", disabled, error: Boolean(error), helperText: error, sx: { width: 140 } };
  if (type === "boolean") {
    return (
      <TextField select {...common} value={typeof value === "boolean" ? String(value) : ""} onChange={(event) => onChange(event.target.value === "true")}>
        <MenuItem value="true">true</MenuItem>
        <MenuItem value="false">false</MenuItem>
      </TextField>
    );
  }
  if (isNumeric(type)) {
    return <TextField {...common} type="number" value={num(value)} onChange={(event) => onChange(parse(event.target.value) ?? 0)} slotProps={{ htmlInput: { step: type === "integer" ? 1 : "any" } }} />;
  }
  return <TextField {...common} value={str(value)} onChange={(event) => onChange(event.target.value)} />;
}

/** The questions and summaries of a rubric as rows to edit; every change reports the whole of both lists. */
export function RubricEditor({ rowKinds, questions, summaries, disabled, onChange, errors }: Props) {
  const kinds = rowKinds.map(rec);
  const kindById = (id: unknown) => kinds.find((kind) => kind.kind_id === id);
  const messages = (prefix: string) => errors.filter((each) => each.field === prefix || each.field.startsWith(`${prefix}.`)).map((each) => each.message);
  const problem = (prefix: string) => {
    const found = messages(prefix);
    return { error: found.length > 0, helperText: found.length > 0 ? found.join(" ") : undefined };
  };
  const elsewhere = errors.filter((each) => !/^(questions|summaries)\.\d+/.test(each.field) && /^(questions|summaries)(\.|$)/.test(each.field));

  const setQuestion = (index: number, patch: Row) => onChange(questions.map((q, at) => (at === index ? { ...q, ...patch } : q)), summaries);
  const setSummary = (index: number, patch: Row) => onChange(questions, summaries.map((s, at) => (at === index ? { ...s, ...patch } : s)));

  const addQuestion = (kindId: string) => {
    const kind = kindById(kindId);
    if (kind) onChange([...questions, questionOf(kind, freshId("q", questions.map((q) => str(q.question_id))))], summaries);
  };
  const removeQuestion = (index: number) => {
    const gone = str(questions[index]?.question_id);
    onChange(
      questions.filter((_, at) => at !== index),
      summaries.filter((s) => s.question_id !== gone),
    );
  };
  const setBound = (index: number, side: "min" | "max", text: string) => {
    const bounds = { ...rec(questions[index]?.bounds) };
    const value = parse(text);
    if (value === null) delete bounds[side];
    else bounds[side] = value;
    const rest = { ...questions[index] };
    delete rest.bounds;
    const next: Row = Object.keys(bounds).length > 0 ? { ...rest, bounds } : rest;
    onChange(questions.map((q, at) => (at === index ? next : q)), summaries);
  };

  const addSummary = () => {
    const first = questions[0];
    if (!first) return;
    onChange(questions, [...summaries, { summary_id: freshId("s", summaries.map((s) => str(s.summary_id))), question_id: first.question_id, operation: "count" }]);
  };
  const setOperation = (index: number, operation: string) => {
    const current = summaries[index] ?? {};
    const rest = { ...current };
    delete rest.predicate;
    const type = questions.find((q) => q.question_id === current.question_id)?.answer_type;
    const predicate = operation === "fraction" ? { comparator: "ge", threshold: type === "boolean" ? true : isNumeric(type) ? 0 : "" } : undefined;
    onChange(questions, summaries.map((s, at) => (at === index ? { ...rest, operation, ...(predicate ? { predicate } : {}) } : s)));
  };
  /** Pointing a summary at another question keeps its operation only if the question's type still allows it. */
  const setSummaryQuestion = (index: number, questionId: string) => {
    const current = summaries[index] ?? {};
    const type = questions.find((q) => q.question_id === questionId)?.answer_type;
    const keep = operationsFor(type).includes(str(current.operation)) && current.operation !== "fraction";
    const rest = { ...current };
    delete rest.predicate;
    const next: Row = keep ? { ...current, question_id: questionId } : { ...rest, question_id: questionId, operation: "count" };
    onChange(questions, summaries.map((s, at) => (at === index ? next : s)));
  };

  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 2 }}>
      <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
        <Typography variant="subtitle2">Questions</Typography>
        {questions.length === 0 && <Typography sx={quiet}>No questions yet.</Typography>}
        {questions.map((question, index) => {
          const kind = kindById(question.kind_id);
          const bounds = rec(question.bounds);
          const prefix = `questions.${index}`;
          const allowed = Array.isArray(question.allowed_values) ? (question.allowed_values as unknown[]).map(String).join(", ") : "";
          return (
            <Box key={index} component="section" aria-label={`Question ${str(question.question_id)}`} sx={{ display: "flex", flexDirection: "column", gap: 1, p: 1.5, border: 1, borderColor: "divider", borderRadius: 1 }}>
              <Box sx={{ display: "flex", gap: 1, alignItems: "flex-start", flexWrap: "wrap" }}>
                <TextField
                  label="Question ID"
                  size="small"
                  value={str(question.question_id)}
                  disabled={disabled}
                  {...problem(`${prefix}.question_id`)}
                  onChange={(event) => {
                    const before = str(question.question_id);
                    const after = event.target.value;
                    onChange(
                      questions.map((q, at) => (at === index ? { ...q, question_id: after } : q)),
                      summaries.map((s) => (s.question_id === before ? { ...s, question_id: after } : s)),
                    );
                  }}
                  sx={{ width: 160 }}
                />
                <TextField
                  label="Text"
                  size="small"
                  value={str(question.text)}
                  disabled={disabled || (kind !== undefined && !hasText(kind))}
                  {...problem(`${prefix}.text`)}
                  onChange={(event) => setQuestion(index, { text: event.target.value })}
                  multiline
                  sx={{ flex: 1, minWidth: 260 }}
                />
                <Button variant="outlined" color="inherit" disabled={disabled} onClick={() => removeQuestion(index)}>
                  {`Remove question ${str(question.question_id)}`}
                </Button>
              </Box>
              <Typography sx={quiet}>
                {[str(kind?.label) || str(question.kind_id) || "Custom", str(question.answer_type), str(question.source), str(question.subject_scope), question.measurement ? `measures ${str(question.measurement)}` : "", question.units ? `in ${str(question.units)}` : ""].filter(Boolean).join(" · ")}
              </Typography>
              {isNumeric(question.answer_type) && (
                <Box sx={{ display: "flex", gap: 1, alignItems: "flex-start" }}>
                  {(["min", "max"] as const).map((side) => (
                    <TextField
                      key={side}
                      label={side === "min" ? "Minimum" : "Maximum"}
                      type="number"
                      size="small"
                      value={num(bounds[side])}
                      disabled={disabled}
                      error={messages(`${prefix}.bounds`).length > 0}
                      helperText={side === "max" && messages(`${prefix}.bounds`).length > 0 ? messages(`${prefix}.bounds`).join(" ") : undefined}
                      onChange={(event) => setBound(index, side, event.target.value)}
                      slotProps={{ htmlInput: { step: question.answer_type === "integer" ? 1 : "any" } }}
                      sx={{ width: 140 }}
                    />
                  ))}
                </Box>
              )}
              {allowed !== "" && <Typography sx={quiet}>{`Allowed values: ${allowed}`}</Typography>}
              {messages(`${prefix}.kind_id`).map((message) => (
                <Typography key={message} color="error" variant="caption">
                  {message}
                </Typography>
              ))}
            </Box>
          );
        })}
        <TextField select label="Add question" size="small" value="" disabled={disabled || kinds.length === 0} onChange={(event) => addQuestion(event.target.value)} sx={{ maxWidth: 320 }}>
          {kinds.map((kind) => (
            <MenuItem key={str(kind.kind_id)} value={str(kind.kind_id)}>
              {str(kind.label) || str(kind.kind_id)}
            </MenuItem>
          ))}
        </TextField>
      </Box>

      <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
        <Typography variant="subtitle2">Summaries</Typography>
        {summaries.length === 0 && <Typography sx={quiet}>No summaries yet.</Typography>}
        {summaries.map((summary, index) => {
          const prefix = `summaries.${index}`;
          const question = questions.find((q) => q.question_id === summary.question_id);
          const type = question?.answer_type;
          const predicate = rec(summary.predicate);
          return (
            <Box key={index} component="section" aria-label={`Summary ${str(summary.summary_id)}`} sx={{ display: "flex", gap: 1, alignItems: "flex-start", flexWrap: "wrap" }}>
              <TextField
                label="Summary ID"
                size="small"
                value={str(summary.summary_id)}
                disabled={disabled}
                {...problem(`${prefix}.summary_id`)}
                onChange={(event) => setSummary(index, { summary_id: event.target.value })}
                sx={{ width: 160 }}
              />
              <TextField
                select
                label="Question"
                size="small"
                value={question ? str(summary.question_id) : ""}
                disabled={disabled}
                {...problem(`${prefix}.question_id`)}
                onChange={(event) => setSummaryQuestion(index, event.target.value)}
                sx={{ width: 160 }}
              >
                {questions.map((each) => (
                  <MenuItem key={str(each.question_id)} value={str(each.question_id)}>
                    {str(each.question_id)}
                  </MenuItem>
                ))}
              </TextField>
              <TextField
                select
                label="Operation"
                size="small"
                value={str(summary.operation)}
                disabled={disabled}
                {...problem(`${prefix}.operation`)}
                onChange={(event) => setOperation(index, event.target.value)}
                sx={{ width: 140 }}
              >
                {operationsFor(type).map((operation) => (
                  <MenuItem key={operation} value={operation}>
                    {operation}
                  </MenuItem>
                ))}
              </TextField>
              {summary.operation === "fraction" && (
                <>
                  <TextField
                    select
                    label="Comparator"
                    size="small"
                    value={str(predicate.comparator) || "ge"}
                    disabled={disabled}
                    onChange={(event) => setSummary(index, { predicate: { ...predicate, comparator: event.target.value } })}
                    sx={{ width: 120 }}
                  >
                    {COMPARATORS.map(([value, label]) => (
                      <MenuItem key={value} value={value}>
                        {label}
                      </MenuItem>
                    ))}
                  </TextField>
                  <Threshold
                    type={type}
                    value={predicate.threshold}
                    disabled={disabled}
                    error={messages(`${prefix}.predicate`).join(" ") || undefined}
                    onChange={(threshold) => setSummary(index, { predicate: { ...predicate, threshold } })}
                  />
                </>
              )}
              <Button variant="outlined" color="inherit" disabled={disabled} onClick={() => onChange(questions, summaries.filter((_, at) => at !== index))}>
                {`Remove summary ${str(summary.summary_id)}`}
              </Button>
            </Box>
          );
        })}
        <Box>
          <Button variant="outlined" color="inherit" disabled={disabled || questions.length === 0} onClick={addSummary}>
            Add summary
          </Button>
        </Box>
      </Box>
      {elsewhere.map((each) => (
        <Typography key={`${each.field}${each.message}`} color="error" variant="caption">
          {each.message}
        </Typography>
      ))}
    </Box>
  );
}
