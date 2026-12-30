import { Box, Button, MenuItem, TextField, Typography } from "@mui/material";
import type { Json } from "./studio";
import { type FieldError, asRecord, messagesFor, problem, str } from "./EditFields";
import { quiet } from "./theme";

type Props = {
  rubric: Json; measurements?: Json[];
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

/** A Contract 1 rubric: questions and the summaries that reduce their answers. */
export function RubricEditor({ measurements=[],rubric, disabled, onChange, errors, prefix = "rubric" }: Props) {
  const questions: Json[] = Array.isArray(rubric.questions) ? (rubric.questions as unknown[]).map(asRecord) : [];
  const summaries: Json[] = Array.isArray(rubric.summaries) ? (rubric.summaries as unknown[]).map(asRecord) : [];
  const emit = (qs: Json[], ss: Json[]) => onChange(normalize(qs, ss));
  const setQuestion = (index: number, patch: Json) => emit(questions.map((q, at) => (at === index ? { ...q, ...patch } : q)), summaries);
  const setSummary = (index: number, patch: Json) => emit(questions, summaries.map((s, at) => (at === index ? { ...s, ...patch } : s)));

  const addQuestion = () =>
    emit(
      [...questions, { id: freshId("q", questions.map((q) => str(q.id))), text: "", scope: "sample", type: "boolean", method: "judge", measurement: null, unit: null, parameters: {}, min: null, max: null, choices: [] }],
      summaries,
    );
  const addSummary = () => {
    const first = questions[0];
    if (first) emit(questions, [...summaries, { id: freshId("s", summaries.map((s) => str(s.id))), question: first.id, operation: "count" }]);
  };
  const setOperation = (index: number, operation: string) => {
    const current = summaries[index] ?? {};
    const rest = {...current}; delete rest.predicate;

    emit(questions, summaries.map((s, at) => (at === index ? { ...rest, operation } : s)));
  };
  const elsewhere = errors.filter((each) => (each.field === prefix || each.field.startsWith(`${prefix}.`)) && !new RegExp(`^${prefix}\\.(questions|summaries)\\.\\d+`).test(each.field));

  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 2 }}>
      <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
        <Typography variant="subtitle2">Questions</Typography>
        {measurements.length>0&&<Box sx={{display:"flex",flexWrap:"wrap",gap:1}}>
         {measurements.map(m=><Button key={str(m.id)} size="small" disabled={disabled||questions.some(q=>q.id===m.id)}
           onClick={()=>emit([...questions,m],summaries)}>Add {str(m.id)}</Button>)}
        </Box>}
        {questions.length === 0 && <Typography sx={quiet}>No questions yet.</Typography>}
        {questions.map((question, index) => {
          const at = `${prefix}.questions.${index}`;
          const measure = question.method === "measure";
          return (
            <Box key={index} component="section" aria-label={`Question ${str(question.id)}`} sx={{ display: "flex", flexDirection: "column", gap: 1, p: 1.5, border: 1, borderColor: "divider", borderRadius: 1 }}>
              <Box sx={{ display: "flex", gap: 1, alignItems: "flex-start", flexWrap: "wrap" }}>
                <TextField
                  label="Question ID"
                  size="small"
                  value={str(question.id)}
                  disabled={disabled}
                  {...problem(errors, `${at}.id`)}
                  onChange={(event) => {
                    const before = question.id;
                    emit(
                      questions.map((q, i) => (i === index ? { ...q, id: event.target.value } : q)),
                      summaries.map((s) => (s.question === before ? { ...s, question: event.target.value } : s)),
                    );
                  }}
                  sx={{ width: 150 }}
                />
                <TextField label="Text" size="small" multiline value={str(question.text)} disabled={disabled} {...problem(errors, `${at}.text`)} onChange={(event) => setQuestion(index, { text: event.target.value })} sx={{ flex: 1, minWidth: 260 }} />
                <Button variant="outlined" color="inherit" disabled={disabled} onClick={() => emit(questions.filter((_, i) => i !== index), summaries)}>
                  {`Remove question ${str(question.id)}`}
                </Button>
              </Box>
              <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap", alignItems: "flex-start" }}>
                <TextField select size="small" label="Scope" value={str(question.scope)} disabled={disabled} onChange={(event) => setQuestion(index, { scope: event.target.value })} sx={{ width: 110 }}>
                  {["run", "sample", "output"].map((v) => (
                    <MenuItem key={v} value={v}>
                      {v}
                    </MenuItem>
                  ))}
                </TextField>
                <TextField select size="small" label="Type" value={str(question.type)} disabled={disabled} onChange={(event) => setQuestion(index, { type: event.target.value, ...(isNumeric(event.target.value) ? {} : { min: null, max: null }) })} sx={{ width: 120 }}>
                  {["boolean", "integer", "number", "text"].map((v) => (
                    <MenuItem key={v} value={v}>
                      {v}
                    </MenuItem>
                  ))}
                </TextField>
                <TextField select size="small" label="Method" value={str(question.method)} disabled={disabled} onChange={(event) => setQuestion(index, { method: event.target.value })} sx={{ width: 110 }}>
                  {["judge", "measure"].map((v) => (
                    <MenuItem key={v} value={v}>
                      {v}
                    </MenuItem>
                  ))}
                </TextField>
                {measure && <TextField size="small" label="Measurement" value={str(question.measurement)} disabled={disabled} {...problem(errors, `${at}.measurement`)} onChange={(event) => setQuestion(index, { measurement: event.target.value || null })} sx={{ width: 170 }} />}
                {isNumeric(question.type) && (
                  <>
                    <TextField size="small" label="Unit" value={str(question.unit)} disabled={disabled} {...problem(errors, `${at}.unit`)} onChange={(event) => setQuestion(index, { unit: event.target.value || null })} sx={{ width: 100 }} />
                    <TextField size="small" type="number" label="Minimum" value={num(question.min)} disabled={disabled} {...problem(errors, `${at}.min`)} onChange={(event) => setQuestion(index, { min: parse(event.target.value) })} sx={{ width: 120 }} />
                    <TextField size="small" type="number" label="Maximum" value={num(question.max)} disabled={disabled} {...problem(errors, `${at}.max`)} onChange={(event) => setQuestion(index, { max: parse(event.target.value) })} sx={{ width: 120 }} />
                  </>
                )}
                <TextField
                  size="small"
                  label="Choices (comma separated)"
                  value={Array.isArray(question.choices) ? (question.choices as unknown[]).join(", ") : ""}
                  disabled={disabled}
                  {...problem(errors, `${at}.choices`)}
                  onChange={(event) =>
                    setQuestion(index, {
                      choices: event.target.value
                        .split(",")
                        .map((each) => each.trim())
                        .filter((each) => each !== "")
                        .map((each) => (isNumeric(question.type) && !Number.isNaN(Number(each)) ? Number(each) : question.type === "boolean" && (each === "true" || each === "false") ? each === "true" : each)),
                    })
                  }
                  sx={{ minWidth: 200 }}
                />
              </Box>
              {messagesFor(errors, `${at}.scope`).concat(messagesFor(errors, `${at}.type`), messagesFor(errors, `${at}.method`), messagesFor(errors, `${at}.parameters`)).map((message) => (
                <Typography key={message} color="error" variant="caption">
                  {message}
                </Typography>
              ))}
            </Box>
          );
        })}
        <Box>
          <Button variant="outlined" color="inherit" disabled={disabled} onClick={addQuestion}>
            Add question
          </Button>
        </Box>
      </Box>

      <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
        <Typography variant="subtitle2">Summaries</Typography>
        {summaries.length === 0 && <Typography sx={quiet}>No summaries yet.</Typography>}
        {summaries.map((summary, index) => {
          const at = `${prefix}.summaries.${index}`;
          const question = questions.find((q) => q.id === summary.question);
          const predicate = asRecord(summary.predicate);
          return (
            <Box key={index} component="section" aria-label={`Summary ${str(summary.id)}`} sx={{ display: "flex", gap: 1, alignItems: "flex-start", flexWrap: "wrap" }}>
              <TextField label="Summary ID" size="small" value={str(summary.id)} disabled={disabled} {...problem(errors, `${at}.id`)} onChange={(event) => setSummary(index, { id: event.target.value })} sx={{ width: 150 }} />
              <TextField select label="Question" size="small" value={question ? str(summary.question) : ""} disabled={disabled} {...problem(errors, `${at}.question`)} onChange={(event) => setSummary(index, { question: event.target.value })} sx={{ width: 150 }}>
                {questions.map((each) => (
                  <MenuItem key={str(each.id)} value={str(each.id)}>
                    {str(each.id)}
                  </MenuItem>
                ))}
              </TextField>
              <TextField select label="Operation" size="small" value={str(summary.operation)} disabled={disabled} {...problem(errors, `${at}.operation`)} onChange={(event) => setOperation(index, event.target.value)} sx={{ width: 130 }}>
                {operationsFor(question?.type).map((operation) => (
                  <MenuItem key={operation} value={operation}>
                    {operation}
                  </MenuItem>
                ))}
              </TextField>
              {summary.operation === "fraction" && (
                <>
                  <TextField select label="Comparator" size="small" value={str(predicate.op) || fractionDefault(question?.type).op} disabled={disabled} onChange={(event) => setSummary(index, { predicate: { ...predicate, op: event.target.value } })} sx={{ width: 110 }}>
                    {OPS.filter(([op]) => isNumeric(question?.type) || op === "eq" || op === "ne").map(([value, label]) => (
                      <MenuItem key={value} value={value}>
                        {label}
                      </MenuItem>
                    ))}
                  </TextField>
                  <Value type={question?.type} value={predicate.value} disabled={disabled} onChange={(value) => setSummary(index, { predicate: { ...predicate, value } })} />
                  {messagesFor(errors, `${at}.predicate`).map((message) => (
                    <Typography key={message} color="error" variant="caption">
                      {message}
                    </Typography>
                  ))}
                </>
              )}
              <Button variant="outlined" color="inherit" disabled={disabled} onClick={() => emit(questions, summaries.filter((_, i) => i !== index))}>
                {`Remove summary ${str(summary.id)}`}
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
