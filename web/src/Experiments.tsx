import type {Schema} from "./studio";
import { useState } from "react";
import { Box, Button, Chip, MenuItem, TextField, Typography } from "@mui/material";
import { type Change, type Json, type StudioProps, type Tab } from "./studio";
import { type FieldError, InputsEditor, Section, asRecord, messagesFor, problem } from "./EditFields";
import { RubricEditor } from "./RubricEditor";
import { SeedEditor } from "./SeedEditor";
import { mono, panel, quiet } from "./theme";

type Props = StudioProps & { tab: Tab };

const COMPARATORS: [string, string][] = [["lt", "<"], ["le", "≤"], ["eq", "="], ["ne", "≠"], ["ge", "≥"], ["gt", ">"]];
const RELATIVES: [string, string][] = [["", "Absolute"], ["difference", "Difference from baseline"], ["fractional_reduction", "Fractional reduction"], ["fractional_increase", "Fractional increase"]];
const list = (value: unknown): Json[] => (Array.isArray(value) ? (value as unknown[]).map(asRecord) : []);
const str = (value: unknown): string => (typeof value === "string" ? value : "");
const shown = (value: unknown): string => (value === undefined || value === null ? "unknown" : typeof value === "object" ? JSON.stringify(value) : String(value));
const fieldsOf = (error: unknown): FieldError[] => {
  const fields = asRecord(error).fields;
  if (Array.isArray(fields) && fields.length > 0) return fields as FieldError[];
  return [{ field: "", message: error instanceof Error ? error.message : "Refused." }];
};

function Select({ label, value, onChange, options, disabled, width = 200 }: { label: string; value: string; onChange: (value: string) => void; options: [string, string][]; disabled?: boolean; width?: number }) {
  return (
    <TextField select size="small" label={label} value={value} disabled={disabled} onChange={(event) => onChange(event.target.value)} sx={{ minWidth: width }}>
      {options.map(([v, text]) => (
        <MenuItem key={v} value={v}>
          {text}
        </MenuItem>
      ))}
    </TextField>
  );
}

const describe = (change: Change): string => `${change.id}${str(asRecord(change.submission).summary) ? " · " + str(asRecord(change.submission).summary) : ""}`;

/** The basis fields a mandate copies from its starting change. */
function basisOf(change: Change | undefined): Json {
  const submission = asRecord(change?.submission);
  return {
    rubric: change?.rubric ?? { questions: [], summaries: [] },
    inputs: submission.inputs ?? {},
    execution_inputs: asRecord(submission.execution).inputs ?? {},
    controls: asRecord(change?.effective_controls),
  };
}

const OWNED = ["start", "donor", "references", "goal", "scope", "context", "first_idea", "max_tries", "samples", "seconds", "rubric", "inputs", "execution_inputs", "controls", "conditions"];
/** Fields whose objection is already shown beside their input. */
const ownedField = (field: string): boolean => OWNED.some((name) => field === name || field.startsWith(`${name}.`) || field.startsWith(`${name}[`));

/** The criteria a change was explored under, from durable reports whether or not they are dismissed. */
function criteria(change: Change, reports: Json[]): { rubric: Json; conditions: Json[] } {
  const report = reports.find((r) => list(r.tries).some((t) => t.change === change.id));
  return { rubric: asRecord(change.rubric), conditions: list(asRecord(report?.mandate).conditions) };
}
const differ = (a: unknown, b: unknown): boolean => JSON.stringify(a) !== JSON.stringify(b);

function MandateForm({ state, act, busy, tab, onDone }: Props & { onDone: () => void }) {
  const defaults = asRecord(state.optimus?.description?.defaults);
  const candidates = state.changes.filter((change) => change.eligible);
  const tip = candidates.find((change) => change.id === tab.tip);
  const [start, setStart] = useState<string>(tip?.id ?? "");
  const [donor, setDonor] = useState("");
  const [references, setReferences] = useState<string[]>([]);
  const [goal, setGoal] = useState("");
  const [scope, setScope] = useState("");
  const [context, setContext] = useState("");
  const [idea, setIdea] = useState("");
  const [tries, setTries] = useState(String(defaults.max_tries ?? 5));
  const [seconds, setSeconds] = useState(defaults.seconds ? String(defaults.seconds) : "");
  const [samples, setSamples] = useState(String(defaults.samples ?? 1));
  const [basis, setBasis] = useState<Json>(basisOf(tip));
  const [objective, setObjective] = useState<Json>({ summary_id: "", sense: "minimize" });
  const [conditions, setConditions] = useState<Json[]>([]);
  const [errors, setErrors] = useState<FieldError[]>([]);
  const [resolvedFor, setResolvedFor] = useState<string | null>(null);
  const donorChange = candidates.find((c) => c.id === donor);
  const startChange = candidates.find((change) => change.id === start);
  const summaries = list(asRecord(basis.rubric).summaries).map((summary) => str(summary.id));
  const summaryOptions: [string, string][] = summaries.map((id) => [id, id]);
  const changeOptions: [string, string][] = candidates.map((change) => [change.id, describe(change)]);
  const set = (patch: Json) => setBasis({ ...basis, ...patch });
  const setCondition = (index: number, patch: Json) => setConditions(conditions.map((each, at) => (at === index ? (patch.type ? patch : { ...each, ...patch }) : each)));

  const records = list(state.optimus?.records);
  const pairKey = `${start}|${donor}`;
  const conflict = Boolean(donorChange && startChange && differ(criteria(startChange, records), criteria(donorChange, records)));
  const unresolved = conflict && resolvedFor !== pairKey;
  const restart = (id: string, clearConditions: boolean) => {
    setBasis(basisOf(candidates.find((change) => change.id === id)));
    setResolvedFor(null);
    if (clearConditions) {
      setConditions([]);
      setObjective({ summary_id: "", sense: "minimize" });
    }
  };
  const choose = (id: string) => {
    setStart(id);
    if (!id || id === donor) setDonor("");
    restart(id, Boolean(donor));
  };
  const chooseDonor = (id: string) => {
    setDonor(id);
    restart(start, true);
  };
  const submit = async () => {
    const mandate: Schema["Mandate"] = {
      start: start || null,
      donor: donor || null,
      references,
      goal,
      scope,
      context,
      first_idea: idea.trim() || null,
      max_tries: Number(tries),
      seconds: seconds.trim() === "" ? null : Number(seconds),
      samples: Number(samples),
      work_limits: asRecord(defaults.work_limits),
      ...basis,
      objective: objective.summary_id ? {summary_id:str(objective.summary_id),sense:objective.sense==="maximize"?"maximize":"minimize"} : null,
      conditions: conditions.map(each=>each.type==="mechanical"?{
        type:"mechanical",summary_id:str(each.summary_id),threshold:Number(each.threshold),
        comparator:each.comparator==="eq"||each.comparator==="ne"||each.comparator==="lt"||each.comparator==="le"||each.comparator==="gt" ? each.comparator:"ge",
        relative:each.relative==="difference"||each.relative==="fractional_increase"||each.relative==="fractional_reduction"?each.relative:null
      }:{type:"interpretive",text:str(each.text),reference:str(each.reference)||null}),
    };
    try {
      setErrors([]);
      await act("explore", { mandate, tab: tab.id });
      onDone();
    } catch (error) {
      setErrors(fieldsOf(error));
    }
  };

  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 2 }}>
      <Section title="Basis" note="Start from scratch or from an ended change with an artifact. A donor asks Optimus to integrate its idea into the start.">
        <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap" }}>
          <Select label="Start" value={start} onChange={choose} options={[["", "From scratch"], ...changeOptions]} disabled={busy} width={260} />
          <Select label="Donor" value={donor} onChange={chooseDonor} options={[["", "None"], ...changeOptions.filter(([id])=>id!==start)]} disabled={busy||!start} width={260} />
          <TextField select size="small" label="References" value={references} disabled={busy} onChange={(event) => setReferences(typeof event.target.value === "string" ? event.target.value.split(",") : event.target.value)} slotProps={{ select: { multiple: true } }} sx={{ minWidth: 260 }} {...problem(errors, "references")}>
            {changeOptions.map(([id, text]) => (
              <MenuItem key={id} value={id}>
                {text}
              </MenuItem>
            ))}
          </TextField>
        </Box>
        {messagesFor(errors, "start").concat(messagesFor(errors, "donor")).map((message) => (
          <Typography key={message} color="error" variant="caption">
            {message}
          </Typography>
        ))}
      </Section>

      <Section title="Mandate">
        <TextField size="small" label="Goal" multiline value={goal} disabled={busy} onChange={(event) => setGoal(event.target.value)} {...problem(errors, "goal")} />
        <TextField size="small" label="Scope (what may change)" multiline value={scope} disabled={busy} onChange={(event) => setScope(event.target.value)} {...problem(errors, "scope")} />
        <TextField size="small" label="Context" multiline value={context} disabled={busy} onChange={(event) => setContext(event.target.value)} {...problem(errors, "context")} />
        <TextField size="small" label="First idea (optional)" multiline value={idea} disabled={busy} onChange={(event) => setIdea(event.target.value)} {...problem(errors, "first_idea")} />
        <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap" }}>
          <TextField size="small" type="number" label="Tries" value={tries} disabled={busy} onChange={(event) => setTries(event.target.value)} sx={{ width: 110 }} {...problem(errors, "max_tries")} />
          <TextField size="small" type="number" label="Samples per try" value={samples} disabled={busy} onChange={(event) => setSamples(event.target.value)} sx={{ width: 140 }} {...problem(errors, "samples")} />
          <TextField size="small" type="number" label="Seconds (optional)" value={seconds} disabled={busy} onChange={(event) => setSeconds(event.target.value)} sx={{ width: 160 }} {...problem(errors, "seconds")} />
        </Box>
      </Section>

      {donorChange && startChange && conflict && (
        <Resolve
          key={pairKey}
          recipient={startChange}
          donor={donorChange}
          reports={records}
          resolved={!unresolved}
          onResolve={(rubric, resolved) => {
            set({ rubric });
            setConditions(resolved);
            setObjective({ summary_id: "", sense: "minimize" });
            setResolvedFor(pairKey);
          }}
        />
      )}
      <Section title="Rubric" note="Questions and summaries the exploration scores each try with. Copied from the start.">
        <RubricEditor methods={state.description.methods} changes={state.changes} rubric={asRecord(basis.rubric)} disabled={busy} errors={errors} onChange={(rubric) => set({ rubric })} />
      </Section>

      <Section title="Objective and conditions" note="Conditions must all hold on the same completed try. No conditions means no verdict.">
        <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap" }}>
          <Select label="Objective summary" value={str(objective.summary_id)} onChange={(summary_id) => setObjective({ ...objective, summary_id })} options={[["", "None"], ...summaryOptions]} disabled={busy} />
          <Select label="Sense" value={str(objective.sense)} onChange={(sense) => setObjective({ ...objective, sense })} options={[["minimize", "Minimize"], ["maximize", "Maximize"]]} disabled={busy || !objective.summary_id} width={140} />
        </Box>
        {conditions.map((condition, index) => {
          const at = `conditions.${index}`;
          const mechanical = condition.type === "mechanical";
          return (
            <Box key={index} sx={{ display: "flex", gap: 1, flexWrap: "wrap", alignItems: "flex-start" }}>
              <Select label="Kind" value={str(condition.type)} onChange={(type) => setCondition(index, type === "mechanical" ? { type, summary_id: summaries[0]??"", comparator: "ge", threshold: 0, relative: "" } : { type, text: "", reference: "" })} options={[["mechanical", "Measured"], ["interpretive", "Interpretive"]]} disabled={busy} width={140} />
              {mechanical ? (
                <>
                  <Select label="Summary" value={str(condition.summary_id)} onChange={(summary_id) => setCondition(index, { summary_id })} options={summaryOptions} disabled={busy} width={150} />
                  <Select label="Comparator" value={str(condition.comparator)} onChange={(comparator) => setCondition(index, { comparator })} options={COMPARATORS} disabled={busy} width={110} />
                  <TextField size="small" type="number" label="Threshold" value={String(condition.threshold ?? 0)} disabled={busy} onChange={(event) => setCondition(index, { threshold: Number(event.target.value) })} sx={{ width: 120 }} {...problem(errors, `${at}.threshold`)} />
                  <Select label="Compared with" value={str(condition.relative)} onChange={(relative) => setCondition(index, { relative })} options={RELATIVES} disabled={busy} width={220} />
                </>
              ) : (
                <>
                  <TextField size="small" label="Condition" value={str(condition.text)} disabled={busy} onChange={(event) => setCondition(index, { text: event.target.value })} sx={{ flex: 1, minWidth: 260 }} {...problem(errors, `${at}.text`)} />
                  <Select label="Reference" value={str(condition.reference)} onChange={(reference) => setCondition(index, { reference })} options={[["", "None"], ...changeOptions]} disabled={busy} width={200} />
                </>
              )}
              <Button color="inherit" variant="outlined" disabled={busy} onClick={() => setConditions(conditions.filter((_, i) => i !== index))}>
                {`Remove condition ${index + 1}`}
              </Button>
              {messagesFor(errors, at).map((message) => (
                <Typography key={message} color="error" variant="caption">
                  {message}
                </Typography>
              ))}
            </Box>
          );
        })}
        <Box>
          <Button color="inherit" variant="outlined" disabled={busy} onClick={() => setConditions([...conditions, { type: "mechanical", summary_id: summaries[0] ?? "", comparator: "ge", threshold: 0, relative: "" }])}>
            Add condition
          </Button>
        </Box>
      </Section>

      <InputsEditor title="Construction inputs" inputs={asRecord(basis.inputs)} disabled={busy} errors={errors} prefix="inputs" onChange={(inputs) => set({ inputs })} />
      <InputsEditor title="Execution inputs" note="Bound to the workflow's declared data inputs for every execution." inputs={asRecord(basis.execution_inputs)} disabled={busy} errors={errors} prefix="execution_inputs" onChange={(execution_inputs) => set({ execution_inputs })} />
      <SeedEditor controls={asRecord(basis.controls)} proposed={asRecord(startChange?.effective_controls)} disabled={busy} errors={errors} onChange={(controls) => set({ controls })} />

      {errors.some((each) => !ownedField(each.field)) && (
        <Box>
          {errors.filter((each) => !ownedField(each.field)).map((each) => (
            <Typography key={each.field + each.message} color="error" variant="caption" sx={{display:"block"}}>
              {each.field ? `${each.field} · ${each.message}` : each.message}
            </Typography>
          ))}
        </Box>
      )}
      <Box sx={{ display: "flex", gap: 1 }}>
        <Button variant="contained" disabled={busy || unresolved || goal.trim() === "" || scope.trim() === "" || Boolean(donor && (!start || donor === start))} onClick={submit}>
          Start exploration
        </Button>
        {unresolved && <Typography sx={quiet}>Resolve the differing criteria first.</Typography>}
        <Button color="inherit" disabled={busy} onClick={onDone}>
          Cancel
        </Button>
      </Box>
    </Box>
  );
}

function Evidence({ evidence: e }: { evidence: Schema["Evidence"] }) {
  const label = e.summary?.id || e.question?.text || e.question?.id || "File citation";
  return (
    <Typography sx={{ ...quiet, ...mono, overflowWrap: "anywhere" }}>
      {label}
      {e.question && ` · ${e.value == null ? "unavailable" : shown(e.value)} · ${e.available}/${e.total} answers · ${e.missing} missing`}
      {e.files?.length ? ` · ${e.files.join(", ")}` : ""}
      {e.reference && ` · reference ${e.reference}`}
      {e.baseline_value != null && ` · baseline ${shown(e.baseline_value)}`}
      {e.answer_ids?.length ? ` · Selected answers · ${e.answer_ids.join(", ")}` : ""}
      {e.comparison != null && ` · ${shown(e.comparison)}`}
    </Typography>
  );
}

const conditionText = (condition: Json): string => {
  if (condition.type === "interpretive") return str(condition.text);
  const op = COMPARATORS.find(([v]) => v === condition.comparator)?.[1] ?? str(condition.comparator);
  return `${str(condition.summary_id)} ${op} ${shown(condition.threshold)}${condition.relative ? ` (${String(condition.relative).replace("_", " ")})` : ""}`;
};

function Report({ record, live, props }: { record: Schema["Report"]; live: Schema["OptimusActivity"] | undefined; props: Props }) {
  const { act, busy, tab } = props;
  const mandate = asRecord(record.mandate);
  const tries = record.tries??[];
  const assessment = record.last_assessment;
  const conditions = list(mandate.conditions);
  const ended = Boolean(record.ended_at);
  const stopping = live?.state === "stopping";
  const id = str(record.id);
  const alternatives = Array.isArray(record.alternatives) ? (record.alternatives as unknown[]).map(str) : [];
  const listedTries = new Set(tries.map((each) => str(each.change)));
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 1.25, pt: 1 }}>
      <details>
        <summary>Accepted mandate and recorded evidence</summary>
        <Box component="pre" sx={{...mono,whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{JSON.stringify(record,null,2)}</Box>
      </details>
      {record.stop_reason && (
        <Typography>
          {`Ended: ${str(record.stop_reason)}`}
          {record.explanation ? ` — ${str(record.explanation)}` : ""}
        </Typography>
      )}
      {list(record.interruptions).map((each, index) => (
        <Typography key={index} color="warning.main" sx={quiet}>{`Interrupted: ${shown(each.reason ?? each.message ?? each)}`}</Typography>
      ))}
      <Typography sx={quiet}>{`Scope: ${str(mandate.scope)}`}</Typography>
      {Boolean(mandate.objective) && <Typography sx={quiet}>{`Objective: ${str(asRecord(mandate.objective).sense)} ${str(asRecord(mandate.objective).summary_id)}`}</Typography>}
      {conditions.map((condition, index) => (
        <Typography key={index} sx={quiet}>{`Condition ${index + 1}: ${conditionText(condition)}`}</Typography>
      ))}
      {record.baseline && (
        <Box>
          <Typography variant="subtitle2">{`Baseline · run ${str(asRecord(record.baseline).run)}`}</Typography>
          {record.baseline.evidence?.map((each, index) => (
            <Evidence key={index} evidence={each} />
          ))}
        </Box>
      )}
      {tries.map((each) => (
        <Box key={String(each.number)} sx={{ p: 1, border: 1, borderColor: "divider", borderRadius: 1, display: "flex", flexDirection: "column", gap: 0.5 }}>
          <Box sx={{ display: "flex", gap: 1, alignItems: "center", flexWrap: "wrap" }}>
            <Typography sx={{ fontWeight: 600 }}>{`Try ${String(each.number)}`}</Typography>
            <Chip size="small" label={str(each.outcome) || "underway"} />
            {each.basis && <Typography sx={quiet}>{`from ${str(each.basis)}`}</Typography>}
            <Box sx={{ flex: 1 }} />
            {each.change && (
              <>
                <Button size="small" color="inherit" disabled={busy} onClick={() => act("open", { tip: str(each.change), from: tab.id })}>
                  {`Open ${str(each.change)}`}
                </Button>
                {(each.outcome === "completed" || alternatives.includes(str(each.change))) && (
                  <Button size="small" variant="outlined" disabled={busy} onClick={() => act("apply", { change: str(each.change), tab: tab.id })}>
                    Apply
                  </Button>
                )}
              </>
            )}
          </Box>
          <Typography sx={{ whiteSpace: "pre-wrap" }}>{shown(each.prescription)}</Typography>
          {each.change && <details><summary>Actual changes and evidence</summary><Box component="pre" sx={{...mono,whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{JSON.stringify({diff:props.state.changes.find(c=>c.id===each.change)?.diff,runs:each.runs,observations:each.observations,assessments:each.assessments},null,2)}</Box></details>}
          {each.reason && <Typography sx={quiet}>{`Why: ${str(each.reason)}`}</Typography>}
          {each.lesson && <Typography sx={quiet}>{`Lesson: ${str(each.lesson)}`}</Typography>}
          {each.assessments?.at(-1)?.lesson && each.assessments.at(-1)?.lesson !== each.lesson &&
            <Typography sx={quiet}>Latest lesson · {each.assessments.at(-1)?.lesson}</Typography>}
          {each.assessments?.at(-1)?.evidence?.map((evidence, index) => (
            <Evidence key={index} evidence={evidence} />
          ))}
          {list(each.diagnostics).map((diagnostic, index) => (
            <Typography key={index} color="error" variant="caption">
              {shown(diagnostic.message ?? diagnostic)}
            </Typography>
          ))}
        </Box>
      ))}
      {record.attainment && <Typography variant="subtitle2">Target met on try {record.attainment.try_number} · {record.attainment.assessment.at}</Typography>}
      {assessment?.at && (
        <Box>
          <Typography variant="subtitle2">{`Latest assessment · ${str(assessment.verdict) || "no verdict"}`}</Typography>
          {assessment.conditions?.map((each, index) => (
            <Box key={index}>
              <Typography sx={quiet}>{`Condition ${each.condition + 1} · ${each.result} — ${each.rationale}`}</Typography>
              {each.evidence && <Evidence evidence={each.evidence} />}
            </Box>
          ))}
          {assessment.rationale && <Typography sx={quiet}>{str(assessment.rationale)}</Typography>}
        </Box>
      )}
      {alternatives.length > 0 && (
        <Box>
          <Typography variant="subtitle2">Completed alternatives</Typography>
          {alternatives.map((change) => (
            <Box key={change} sx={{ display: "flex", gap: 1, alignItems: "center" }}>
              <Typography sx={mono}>{change}</Typography>
              <Button size="small" color="inherit" disabled={busy} onClick={() => act("open", { tip: change, from: tab.id })}>
                {`Open ${change}`}
              </Button>
              {!listedTries.has(change) && (
                <Button size="small" variant="outlined" disabled={busy} onClick={() => act("apply", { change, tab: tab.id })}>
                  {`Apply ${change}`}
                </Button>
              )}
            </Box>
          ))}
        </Box>
      )}
      {Array.isArray(record.limitations) && record.limitations.length > 0 && <Typography sx={quiet}>{`Limitations: ${(record.limitations as unknown[]).map(shown).join("; ")}`}</Typography>}
      {record.usage && <Typography sx={{ ...quiet, ...mono }}>{`Usage: ${shown(record.usage)}`}</Typography>}
      <Box sx={{ display: "flex", gap: 1 }}>
        {!ended && live && (
          <Button size="small" color="warning" variant="outlined" disabled={stopping} onClick={() => act("stop_search", { id })}>
            {stopping ? "Stopping…" : "Stop"}
          </Button>
        )}

        {(ended || !live) && (
          <Button size="small" color="inherit" disabled={busy} onClick={() => act("dismiss", { id })}>
            Dismiss
          </Button>
        )}
      </Box>
    </Box>
  );
}

/** T6: delegated explorations for this tab, collapsed to a single line unless opened. */
export function Experiments(props: Props) {
  const { state } = props;
  const optimus = state.optimus;
  const [open, setOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const [shownId, setShownId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const attempt: Props["act"] = async (action,args) => {
    setActionError(null);
    try {
      await props.act(action,args);
    } catch (error) {
      setActionError(error instanceof Error ? error.message : "Exploration action failed.");
    }
  };
  if (!optimus) return null;

  const records = optimus.records;
  const activity = optimus.activity??[];
  const listed = optimus.list;
  const liveKnown = Array.isArray(optimus.activity);
  const liveFor = (id: string) => activity.find((each) => each.id === id);
  const running = activity.length;
  const hidden = new Set(Array.isArray(optimus.dismissed) ? (optimus.dismissed as unknown[]).map(str) : []);
  const rows = listed.filter((row) => !hidden.has(str(row.id))).map((row) => records.find((r) => r.id === row.id) ?? row);
  const dismissedRows = listed.filter((row) => hidden.has(str(row.id))).map((row) => records.find((r) => r.id === row.id) ?? row);
  const problemText = typeof optimus.error === "string" ? optimus.error : null;

  return (
    <Box component="section" aria-label="Explorations" sx={{ ...panel, display: "flex", flexDirection: "column", gap: 1, py: 1.25 }}>
      <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
        <Button color="inherit" size="small" onClick={() => setOpen(!open)} aria-expanded={open}>
          {open ? "▾" : "▸"} Explorations
        </Button>
        <Typography sx={quiet}>{rows.length === 0 ? "None yet" : `${rows.length} shown${liveKnown ? `, ${running} running` : ", live status unknown"}`}</Typography>
        <Box sx={{ flex: 1 }} />
        {!creating && optimus.description && (
          <Button size="small" variant="outlined" color="inherit" disabled={props.busy} onClick={() => { setOpen(true); setCreating(true); }}>
            New exploration
          </Button>
        )}
      </Box>
      {actionError && <Typography role="alert" color="error">{actionError}</Typography>}
      {problemText && (
        <Typography role="alert" color="warning.main" sx={quiet}>
          {optimus.stale ? `Showing the last known explorations; they may be out of date. ${problemText}` : problemText}
        </Typography>
      )}
      {open && creating && <MandateForm {...props} onDone={() => setCreating(false)} />}
      {open &&
        !creating &&
        rows.map((row) => {
          const id = str(row.id);
          const mandate = asRecord(row.mandate);
          const live = liveFor(id);
          const status = live ? `${str(live.state)}${live.phase ? ` · ${str(live.phase)}` : ""}${live.try_number ? ` · try ${shown(live.try_number)}` : ""}` : row.stop_reason ? str(row.stop_reason) : liveKnown ? (row.ended_at ? "ended" : "not running") : "unknown";
          const tries = list(row.tries).length || Number(asRecord(row.progress).tries ?? 0);
          const expanded = shownId === id;
          return (
            <Box key={id} sx={{ borderTop: 1, borderColor: "divider", pt: 1 }}>
              <Box
                role="button"
                tabIndex={0}
                aria-expanded={expanded}
                sx={{ display: "flex", gap: 1, alignItems: "center", cursor: "pointer" }}
                onClick={() => setShownId(expanded ? null : id)}
                onKeyDown={(event:React.KeyboardEvent) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    setShownId(expanded ? null : id);
                  }
                }}
              >
                <Typography sx={{ flex: 1, fontWeight: 600 }}>{str(mandate.goal) || str(row.goal) || id}</Typography>
                <Chip size="small" color={live ? "primary" : "default"} label={status} />
                {Boolean(row.verdict) && <Chip size="small" variant="outlined" label={str(row.verdict)} />}
                <Typography sx={quiet}>{`${tries} ${tries === 1 ? "try" : "tries"}`}</Typography>
              </Box>
              {expanded && records.filter(each=>each.id===id).map(report=><Report key={report.id} record={report} live={live} props={{...props,act:attempt}} />)}
              {expanded && !records.some((each) => each.id === id) && <Typography sx={quiet}>Report unavailable until Optimus can be read again.</Typography>}
            </Box>
          );
        })}
      {open && !creating && dismissedRows.length > 0 && (
        <Box sx={{ borderTop: 1, borderColor: "divider", pt: 1 }}>
          <Typography sx={quiet}>{`${dismissedRows.length} dismissed`}</Typography>
          {dismissedRows.map((row) => (
            <Box key={str(row.id)} sx={{ display: "flex", gap: 1, alignItems: "center" }}>
              <Typography sx={{ flex: 1 }}>{str(asRecord(row.mandate).goal) || str(row.goal) || str(row.id)}</Typography>
              <Button size="small" color="inherit" onClick={() => attempt("reveal", { id: str(row.id) })}>
                {`Show ${str(row.id)}`}
              </Button>
            </Box>
          ))}
        </Box>
      )}
      {open && !creating && rows.length === 0 && <Typography sx={quiet}>Delegate a bounded exploration. Nothing starts until you approve its mandate.</Typography>}
    </Box>
  );
}

function Resolve({ recipient, donor, reports, resolved, onResolve }: { recipient: Change; donor: Change; reports: Json[]; resolved: boolean; onResolve: (rubric: Json, conditions: Json[]) => void }) {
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
        questions: [...list(a.rubric.questions), ...list(b.rubric.questions).map((q) => ({ ...q, id: questions.get(str(q.id)) }))],
        summaries: [...list(a.rubric.summaries), ...list(b.rubric.summaries).map((q) => ({ ...q, id: summaries.get(str(q.id)), question: questions.get(str(q.question)) }))],
      },
      [...a.conditions, ...b.conditions.map((c) => (c.summary_id ? { ...c, summary_id: summaries.get(str(c.summary_id)) } : c))],
    );
  };
  return (
    <Section title="Resolve criteria" note="The recipient and donor were explored under different criteria. Choose which definitions to copy; the choice applies to this pair only. Edit or remove individual items below.">
      <Box sx={{ display: "grid", gridTemplateColumns: "repeat(2,minmax(0,1fr))", gap: 1 }}>
        {[a, b].map((entry, i) => (
          <Box key={i}>
            <Button onClick={() => onResolve(entry.rubric, entry.conditions)}>Use {i ? "donor" : "recipient"}</Button>
            <Box component="pre" sx={{ ...mono, maxHeight: 240, overflow: "auto" }}>{JSON.stringify(entry, null, 2)}</Box>
          </Box>
        ))}
      </Box>
      <Button onClick={keepBoth}>Keep both with distinct names</Button>
      <Button onClick={() => onResolve({ questions: [], summaries: [] }, [])}>Drop both</Button>
      {resolved && <Typography sx={quiet}>Criteria resolved for this pair.</Typography>}
    </Section>
  );
}
