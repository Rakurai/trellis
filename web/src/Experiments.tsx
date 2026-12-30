import type { Schema } from "./studio";
import { useState } from "react";
import { Alert, Box, Button, Chip, MenuItem, TextField, Typography } from "@mui/material";
import { type Change, type FieldError, type Json, type StudioProps, type Tab, fieldsOf } from "./studio";
import { InputsEditor, Section, asRecord, messagesFor, problem } from "./EditFields";
import { EvidenceCard, cardTitle } from "./EvidenceCard";
import { RubricEditor } from "./RubricEditor";
import { SeedEditor } from "./SeedEditor";
import { stable } from "./RunEvidence";
import { mono, panel, quiet } from "./theme";

type Props = StudioProps & { tab: Tab };

const COMPARATORS: [string, string][] = [
  ["lt", "<"],
  ["le", "≤"],
  ["eq", "="],
  ["ne", "≠"],
  ["ge", "≥"],
  ["gt", ">"],
];
const RELATIVES: [string, string][] = [
  ["", "Absolute"],
  ["difference", "Difference from baseline"],
  ["fractional_reduction", "Fractional reduction"],
  ["fractional_increase", "Fractional increase"],
];
const list = (value: unknown): Json[] => (Array.isArray(value) ? (value as unknown[]).map(asRecord) : []);
const str = (value: unknown): string => (typeof value === "string" ? value : "");

function Select({
  label,
  value,
  onChange,
  options,
  disabled,
  width = 200,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: [string, string][];
  disabled?: boolean;
  width?: number;
}) {
  return (
    <TextField
      select
      size="small"
      label={label}
      value={value}
      disabled={disabled}
      onChange={(event) => onChange(event.target.value)}
      sx={{ minWidth: width }}
    >
      {options.map(([v, text]) => (
        <MenuItem key={v} value={v}>
          {text}
        </MenuItem>
      ))}
    </TextField>
  );
}

const describe = (change: Change): string => `${change.id} · ${cardTitle(change)}`;

/** The criteria later work inherits: the approved extensions when present, else the original rubric. */
const rubricOf = (change: Change | undefined): Schema["DraftRubric"] =>
  change?.evaluation?.effective ?? change?.rubric ?? { questions: [], summaries: [] };

/** The basis fields a mandate copies from its starting change. */
function basisOf(change: Change | undefined): Json {
  const submission = asRecord(change?.submission);
  return {
    rubric: rubricOf(change),
    inputs: submission.inputs ?? {},
    execution_inputs: asRecord(submission.execution).inputs ?? {},
    controls: asRecord(change?.effective_controls),
  };
}

const OWNED = [
  "start",
  "donor",
  "references",
  "goal",
  "scope",
  "context",
  "first_idea",
  "max_tries",
  "samples",
  "seconds",
  "rubric",
  "inputs",
  "execution_inputs",
  "controls",
  "conditions",
];
/** Fields whose objection is already shown beside their input. */
const ownedField = (field: string): boolean =>
  OWNED.some((name) => field === name || field.startsWith(`${name}.`) || field.startsWith(`${name}[`));

/** The criteria a change was explored under, from durable reports whether or not they are dismissed. */
function criteria(change: Change, reports: Json[]): { rubric: Json; conditions: Json[] } {
  const report = reports.find((r) => list(r.tries).some((t) => t.change === change.id));
  return { rubric: asRecord(rubricOf(change)), conditions: list(asRecord(report?.mandate).conditions) };
}
const differ = (a: unknown, b: unknown): boolean => stable(a) !== stable(b);

function MandateForm({
  state,
  act,
  busy,
  tab,
  onDone,
  initial,
}: Props & { onDone: () => void; initial?: Schema["Mandate"] }) {
  const defaults = asRecord(state.optimus?.description?.defaults);
  const candidates = state.changes.filter((change) => change.eligible);
  const tip = candidates.find((change) => change.id === tab.tip);
  const [start, setStart] = useState(initial ? (initial.start ?? "") : (tip?.id ?? ""));
  const [donor, setDonor] = useState(initial?.donor ?? "");
  const [references, setReferences] = useState<string[]>(initial?.references ?? []);
  const [goal, setGoal] = useState(initial?.goal ?? "");
  const [scope, setScope] = useState(initial?.scope ?? "");
  const [context, setContext] = useState(initial?.context ?? "");
  const [idea, setIdea] = useState(initial?.first_idea ?? "");
  const [tries, setTries] = useState(String(initial?.max_tries ?? defaults.max_tries ?? 5));
  const [seconds, setSeconds] = useState(String((initial ? initial.seconds : defaults.seconds) ?? ""));
  const [samples, setSamples] = useState(String(initial?.samples ?? defaults.samples ?? 1));
  const [basis, setBasis] = useState<Json>(() =>
    initial
      ? {
          rubric: initial.rubric ?? {},
          inputs: initial.inputs ?? {},
          execution_inputs: initial.execution_inputs ?? {},
          controls: initial.controls ?? {},
        }
      : basisOf(tip),
  );
  const [objective, setObjective] = useState<Json>(initial?.objective ?? { summary_id: "", sense: "minimize" });
  const [conditions, setConditions] = useState<Json[]>(initial?.conditions ?? []);
  const [errors, setErrors] = useState<FieldError[]>([]);
  const [resolvedFor, setResolvedFor] = useState<string | null>(initial ? `${start}|${donor}` : null);
  const project = state.project?.path;
  const donorChange = candidates.find((c) => c.id === donor);
  const startChange = candidates.find((change) => change.id === start);
  const summaries = list(asRecord(basis.rubric).summaries).map((summary) => str(summary.id));
  const summaryOptions: [string, string][] = summaries.map((id) => [id, id]);
  const changeOptions: [string, string][] = candidates.map((change) => [change.id, describe(change)]);
  const set = (patch: Json) => setBasis((current) => ({ ...current, ...patch }));
  const setCondition = (index: number, patch: Json) =>
    setConditions(conditions.map((each, at) => (at === index ? (patch.type ? patch : { ...each, ...patch }) : each)));

  const records = list(state.optimus?.records);
  const pairKey = `${start}|${donor}`;
  const conflict = Boolean(
    donorChange && startChange && differ(criteria(startChange, records), criteria(donorChange, records)),
  );
  const unresolved = conflict && resolvedFor !== pairKey;
  // Continuing this branch's own tip would compete with its draft or other work; an earlier start or scratch branches instead.
  const last = tab.entries?.at(-1);
  const occupied = Boolean(
    tab.draft || tab.pending || tab.replying || (last && "search" in last && !last.adopted && !last.dismissed),
  );
  const continuing = (start || null) === tab.tip;
  const missing = [start, donor, ...references].filter((id) => id && !candidates.some((c) => c.id === id));
  const blocked = continuing && occupied;
  const changed = initial && (initial.start ?? "") !== start;
  const prior = initial?.rubric;
  const checked = (rubric: unknown) =>
    [...list(asRecord(rubric).questions), ...list(asRecord(rubric).summaries)].map((item) => str(item.id)).join(", ") ||
    "none";
  // A donor never relaxes protection on an ordinary continuation.
  const emptySplit = tab.basis === start && !tab.external && !tab.entries?.length;
  const protectedStart =
    Boolean(start) && continuing && !emptySplit && Boolean(rubricOf(startChange).questions?.length);
  const inherited = rubricOf(startChange);
  const current = asRecord(basis.rubric);
  const questions = list(current.questions);
  const summariesNow = list(current.summaries);
  const outdated =
    protectedStart &&
    (inherited.questions?.some((q) =>
      differ(
        q,
        questions.find((row) => row.id === q.id),
      ),
    ) ||
      inherited.summaries?.some((s) =>
        differ(
          s,
          summariesNow.find((row) => row.id === s.id),
        ),
      ));
  const useInherited = () =>
    set({
      rubric: {
        questions: [
          ...(inherited.questions ?? []),
          ...questions.filter((row) => !inherited.questions?.some((q) => q.id === row.id)),
        ],
        summaries: [
          ...(inherited.summaries ?? []),
          ...summariesNow.filter((row) => !inherited.summaries?.some((s) => s.id === row.id)),
        ],
      },
    });
  const warnings = [startChange, donorChange].flatMap((change) =>
    change?.evaluation?.warning ? [change.evaluation.warning] : [],
  );
  const choose = (id: string) => {
    setStart(id);
    if (!id || id === donor) setDonor("");
    setBasis(basisOf(candidates.find((change) => change.id === id)));
    setResolvedFor(null);
    setConditions([]);
    setObjective({ summary_id: "", sense: "minimize" });
  };
  const chooseDonor = (id: string) => {
    setDonor(id);
    setResolvedFor(null);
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
      work_limits: initial ? (initial.work_limits ?? {}) : asRecord(defaults.work_limits),
      ...basis,
      objective: objective.summary_id
        ? { summary_id: str(objective.summary_id), sense: objective.sense === "maximize" ? "maximize" : "minimize" }
        : null,
      conditions: conditions.map((each) =>
        each.type === "mechanical"
          ? {
              type: "mechanical",
              summary_id: str(each.summary_id),
              threshold: Number(each.threshold),
              comparator:
                each.comparator === "eq" ||
                each.comparator === "ne" ||
                each.comparator === "lt" ||
                each.comparator === "le" ||
                each.comparator === "gt"
                  ? each.comparator
                  : "ge",
              relative:
                each.relative === "difference" ||
                each.relative === "fractional_increase" ||
                each.relative === "fractional_reduction"
                  ? each.relative
                  : null,
            }
          : { type: "interpretive", text: str(each.text), reference: str(each.reference) || null },
      ),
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
      <Section
        title="Basis"
        note="Start from scratch or from an ended change with an artifact. A donor asks Optimus to integrate its idea into the start."
      >
        <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap" }}>
          <Select
            label="Start"
            value={start}
            onChange={choose}
            options={[["", "From scratch"], ...changeOptions]}
            disabled={busy}
            width={260}
          />
          <Select
            label="Donor"
            value={donor}
            onChange={chooseDonor}
            options={[["", "None"], ...changeOptions.filter(([id]) => id !== start)]}
            disabled={busy || !start}
            width={260}
          />
          <TextField
            select
            size="small"
            label="References"
            value={references}
            disabled={busy}
            onChange={(event) =>
              setReferences(typeof event.target.value === "string" ? event.target.value.split(",") : event.target.value)
            }
            slotProps={{ select: { multiple: true } }}
            sx={{ minWidth: 260 }}
            {...problem(errors, "references")}
          >
            {changeOptions.map(([id, text]) => (
              <MenuItem key={id} value={id}>
                {text}
              </MenuItem>
            ))}
          </TextField>
        </Box>
        {messagesFor(errors, "start")
          .concat(messagesFor(errors, "donor"))
          .map((message) => (
            <Typography key={message} color="error" variant="caption">
              {message}
            </Typography>
          ))}
        {initial && (
          <Alert severity="info">
            New request from saved settings. Changing the start replaces inputs, controls and checks with those of the
            new start and resets the objective and conditions.
          </Alert>
        )}
        {changed && (
          <Typography sx={quiet}>
            Previous checks: {checked(prior)}. Inherited here: {checked(rubricOf(startChange))}.
          </Typography>
        )}
        {missing.length > 0 && (
          <Alert severity="warning">
            Unavailable workflows: {missing.join(", ")}. Choose available workflows or clear the references.
          </Alert>
        )}
        {missing.some((id) => references.includes(id)) && (
          <Button onClick={() => setReferences(references.filter((id) => !missing.includes(id)))}>
            Clear unavailable references
          </Button>
        )}
        <Typography sx={quiet}>
          {continuing ? `Continues ${tab.title}` : "Creates a new branch"} ·{" "}
          {startChange ? describe(startChange) : start || "From scratch"}
        </Typography>
        {blocked && (
          <Typography role="alert" color="warning.main" sx={quiet}>
            This branch has a draft or other work in progress. Start from an earlier change or from scratch to explore
            on a new branch.
          </Typography>
        )}
      </Section>

      <Section title="Mandate">
        <TextField
          size="small"
          label="Goal"
          multiline
          value={goal}
          disabled={busy}
          onChange={(event) => setGoal(event.target.value)}
          {...problem(errors, "goal")}
        />
        <TextField
          size="small"
          label="Scope (what may change)"
          multiline
          value={scope}
          disabled={busy}
          onChange={(event) => setScope(event.target.value)}
          {...problem(errors, "scope")}
        />
        <TextField
          size="small"
          label="Context"
          multiline
          value={context}
          disabled={busy}
          onChange={(event) => setContext(event.target.value)}
          {...problem(errors, "context")}
        />
        <TextField
          size="small"
          label="First idea (optional)"
          multiline
          value={idea}
          disabled={busy}
          onChange={(event) => setIdea(event.target.value)}
          {...problem(errors, "first_idea")}
        />
        <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap" }}>
          <TextField
            size="small"
            type="number"
            label="Tries"
            value={tries}
            disabled={busy}
            onChange={(event) => setTries(event.target.value)}
            sx={{ width: 110 }}
            {...problem(errors, "max_tries")}
          />
          <TextField
            size="small"
            type="number"
            label="Samples per try"
            value={samples}
            disabled={busy}
            onChange={(event) => setSamples(event.target.value)}
            sx={{ width: 140 }}
            {...problem(errors, "samples")}
          />
          <TextField
            size="small"
            type="number"
            label="Seconds (optional)"
            value={seconds}
            disabled={busy}
            onChange={(event) => setSeconds(event.target.value)}
            sx={{ width: 160 }}
            {...problem(errors, "seconds")}
          />
        </Box>
      </Section>

      {donorChange && startChange && conflict && (
        <Resolve
          key={pairKey}
          protectRecipient={protectedStart}
          recipient={startChange}
          donor={donorChange}
          reports={records}
          resolved={!unresolved}
          onResolve={(rubric, resolved) => {
            if (rubric) {
              set({ rubric });
              setConditions(resolved);
              setObjective({ summary_id: "", sense: "minimize" });
            }
            setResolvedFor(pairKey);
          }}
        />
      )}
      {warnings.map((warning) => (
        <Alert key={warning} severity="warning">
          {warning} Correct this before exploring.
        </Alert>
      ))}
      <Section title="Rubric" note="Questions and summaries scored on each try.">
        {protectedStart && (
          <Box sx={{ display: "flex", gap: 1, alignItems: "center", flexWrap: "wrap" }}>
            <Typography sx={quiet}>
              Inherited questions and summaries are protected here. You can add new ones.
            </Typography>
            <Button
              size="small"
              color="inherit"
              variant="outlined"
              disabled={busy}
              onClick={() =>
                void act("open", { tip: start, from: tab.id })
                  .then(onDone)
                  .catch((error) => setErrors(fieldsOf(error)))
              }
            >
              New branch from here
            </Button>
          </Box>
        )}
        {outdated && (
          <Alert severity="warning">
            Inherited checks are missing or differ. Use their current definitions to continue, or open a new branch to
            edit them.
            <Button onClick={useInherited}>Use current inherited checks</Button>
          </Alert>
        )}
        <RubricEditor
          key={pairKey}
          inherited={protectedStart ? rubricOf(startChange) : undefined}
          methods={state.description.methods}
          changes={state.changes}
          rubric={asRecord(basis.rubric)}
          project={project}
          disabled={busy}
          errors={errors}
          onChange={(rubric) => set({ rubric })}
        />
      </Section>

      <Section
        title="Objective and conditions"
        note="Conditions must all hold on the same completed try. No conditions means no verdict."
      >
        <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap" }}>
          <Select
            label="Objective summary"
            value={str(objective.summary_id)}
            onChange={(summary_id) => setObjective({ ...objective, summary_id })}
            options={[["", "None"], ...summaryOptions]}
            disabled={busy}
          />
          <Select
            label="Sense"
            value={str(objective.sense)}
            onChange={(sense) => setObjective({ ...objective, sense })}
            options={[
              ["minimize", "Minimize"],
              ["maximize", "Maximize"],
            ]}
            disabled={busy || !objective.summary_id}
            width={140}
          />
        </Box>
        {conditions.map((condition, index) => {
          const at = `conditions.${index}`;
          const mechanical = condition.type === "mechanical";
          return (
            <Box key={index} sx={{ display: "flex", gap: 1, flexWrap: "wrap", alignItems: "flex-start" }}>
              <Select
                label="Kind"
                value={str(condition.type)}
                onChange={(type) =>
                  setCondition(
                    index,
                    type === "mechanical"
                      ? { type, summary_id: summaries[0] ?? "", comparator: "ge", threshold: 0, relative: "" }
                      : { type, text: "", reference: "" },
                  )
                }
                options={[
                  ["mechanical", "Measured"],
                  ["interpretive", "Interpretive"],
                ]}
                disabled={busy}
                width={140}
              />
              {mechanical ? (
                <>
                  <Select
                    label="Summary"
                    value={str(condition.summary_id)}
                    onChange={(summary_id) => setCondition(index, { summary_id })}
                    options={summaryOptions}
                    disabled={busy}
                    width={150}
                  />
                  <Select
                    label="Comparator"
                    value={str(condition.comparator)}
                    onChange={(comparator) => setCondition(index, { comparator })}
                    options={COMPARATORS}
                    disabled={busy}
                    width={110}
                  />
                  <TextField
                    size="small"
                    type="number"
                    label="Threshold"
                    value={String(condition.threshold ?? 0)}
                    disabled={busy}
                    onChange={(event) => setCondition(index, { threshold: Number(event.target.value) })}
                    sx={{ width: 120 }}
                    {...problem(errors, `${at}.threshold`)}
                  />
                  <Select
                    label="Compared with"
                    value={str(condition.relative)}
                    onChange={(relative) => setCondition(index, { relative })}
                    options={RELATIVES}
                    disabled={busy}
                    width={220}
                  />
                </>
              ) : (
                <>
                  <TextField
                    size="small"
                    label="Condition"
                    value={str(condition.text)}
                    disabled={busy}
                    onChange={(event) => setCondition(index, { text: event.target.value })}
                    sx={{ flex: 1, minWidth: 260 }}
                    {...problem(errors, `${at}.text`)}
                  />
                  <Select
                    label="Reference"
                    value={str(condition.reference)}
                    onChange={(reference) => setCondition(index, { reference })}
                    options={[["", "None"], ...changeOptions]}
                    disabled={busy}
                    width={200}
                  />
                </>
              )}
              <Button
                color="inherit"
                variant="outlined"
                disabled={busy}
                onClick={() => setConditions(conditions.filter((_, i) => i !== index))}
              >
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
          <Button
            color="inherit"
            variant="outlined"
            disabled={busy}
            onClick={() =>
              setConditions([
                ...conditions,
                { type: "mechanical", summary_id: summaries[0] ?? "", comparator: "ge", threshold: 0, relative: "" },
              ])
            }
          >
            Add condition
          </Button>
        </Box>
      </Section>

      <InputsEditor
        key={`inputs${pairKey}`}
        title="Construction inputs"
        inputs={asRecord(basis.inputs)}
        project={project}
        disabled={busy}
        errors={errors}
        prefix="inputs"
        onChange={(inputs) => set({ inputs })}
      />
      <InputsEditor
        key={`execution${pairKey}`}
        title="Execution inputs"
        note="Bound to the workflow's declared data inputs for every execution."
        inputs={asRecord(basis.execution_inputs)}
        project={project}
        disabled={busy}
        errors={errors}
        prefix="execution_inputs"
        onChange={(execution_inputs) => set({ execution_inputs })}
      />
      <SeedEditor
        controls={asRecord(basis.controls)}
        proposed={asRecord(startChange?.effective_controls)}
        disabled={busy}
        errors={errors}
        onChange={(controls) => set({ controls })}
      />

      {errors.some((each) => !ownedField(each.field)) && (
        <Box>
          {errors
            .filter((each) => !ownedField(each.field))
            .map((each) => (
              <Typography key={each.field + each.message} color="error" variant="caption" sx={{ display: "block" }}>
                {each.field ? `${each.field} · ${each.message}` : each.message}
              </Typography>
            ))}
        </Box>
      )}
      <Box sx={{ display: "flex", gap: 1 }}>
        <Button
          variant="contained"
          disabled={
            busy ||
            blocked ||
            outdated ||
            missing.length > 0 ||
            unresolved ||
            warnings.length > 0 ||
            goal.trim() === "" ||
            scope.trim() === "" ||
            Boolean(donor && (!start || donor === start))
          }
          onClick={submit}
        >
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

const shown = (value: unknown): string =>
  value === undefined || value === null ? "unknown" : typeof value === "object" ? JSON.stringify(value) : String(value);
/** A summary by what it measures, falling back to its identifier when the rubric no longer lists it. */
const named = (rubric: Schema["Rubric"] | undefined, summaryId: string): string => {
  const question = rubric?.summaries?.find((each) => each.id === summaryId)?.question;
  const text = rubric?.questions?.find((each) => each.id === question)?.text;
  return text ? `${text} (${summaryId})` : summaryId;
};

function Evidence({ evidence: e, rubric }: { evidence: Schema["Evidence"]; rubric?: Schema["Rubric"] }) {
  const metric = e.summary?.id ?? e.summary_id;
  const label = (metric && named(rubric, metric)) || e.question?.text || e.question?.id || "File citation";
  return (
    <Typography sx={{ ...quiet, ...mono, overflowWrap: "anywhere" }}>
      {label}
      {(e.question || metric) &&
        ` · ${e.value == null ? "unavailable" : shown(e.value)} · ${e.available}/${e.total} answers · ${e.missing} missing`}
      {e.files?.length ? ` · ${e.files.join(", ")}` : ""}
      {e.reference && ` · reference ${e.reference}`}
      {e.baseline_value != null && ` · baseline ${shown(e.baseline_value)}`}
      {e.answer_ids?.length ? ` · Selected answers · ${e.answer_ids.join(", ")}` : ""}
      {e.comparison != null && ` · ${shown(e.comparison)}`}
    </Typography>
  );
}

const conditionText = (condition: Json, rubric?: Schema["Rubric"]): string => {
  if (condition.type === "interpretive") return str(condition.text);
  const op = COMPARATORS.find(([v]) => v === condition.comparator)?.[1] ?? str(condition.comparator);
  return `${named(rubric, str(condition.summary_id))} ${op} ${shown(condition.threshold)}${condition.relative ? ` (${String(condition.relative).replace("_", " ")})` : ""}`;
};

/** One reading of a try or search: the verdict with its lesson, reasons, named objective, conditions and evidence. */
function Interpretation({ a, title, rubric }: { a: Schema["Assessment"]; title: string; rubric?: Schema["Rubric"] }) {
  return (
    <Box component="section" aria-label={`${title} ${a.at}`} sx={{ pl: 1, borderLeft: 2, borderColor: "divider" }}>
      <Typography variant="subtitle2">{`${title} · ${a.at} · ${a.verdict ?? "no verdict"}`}</Typography>
      {a.lesson && <Typography sx={quiet}>{`Lesson: ${a.lesson}`}</Typography>}
      {a.reason && <Typography sx={quiet}>{`Reason: ${a.reason}`}</Typography>}
      {a.rationale && <Typography sx={quiet}>{a.rationale}</Typography>}
      {a.objective && (
        <Typography
          sx={quiet}
        >{`Objective: ${a.objective.sense} ${named(rubric, a.objective.summary_id)} · ${shown(a.objective.value)} · baseline ${shown(a.objective.baseline_value)}`}</Typography>
      )}
      {a.conditions?.map((each, index) => (
        <Box key={index}>
          <Typography sx={quiet}>{`Condition ${each.condition + 1} · ${each.result} — ${each.rationale}`}</Typography>
          {each.evidence && <Evidence evidence={each.evidence} rubric={rubric} />}
        </Box>
      ))}
      {a.evidence?.map((each, index) => (
        <Evidence key={index} evidence={each} rubric={rubric} />
      ))}
    </Box>
  );
}

/** What an attempt can truthfully be said to be doing, from its own record, the report's end and the live activity. */
function statusOf(each: Schema["Try"], record: Schema["Report"], live?: Schema["OptimusActivity"]): string {
  if (each.outcome) return each.outcome;
  if (each.ended_at || record.ended_at) return "Ended without an outcome";
  if (live?.try_number == null) return "Status unknown";
  return live.try_number === each.number ? "Underway" : "Unfinished";
}

function Report({ record, live }: { record: Schema["Report"]; live?: Schema["OptimusActivity"] }) {
  const mandate = asRecord(record.mandate);
  const rubric = record.mandate.rubric;
  const conditions = list(mandate.conditions);
  const pending = live?.active;
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 1.25, pt: 1 }}>
      <details>
        <summary>Accepted mandate and recorded evidence</summary>
        <Box component="pre" sx={{ ...mono, whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
          {JSON.stringify(record, null, 2)}
        </Box>
      </details>
      {record.phase === "interrupted" && (
        <Alert severity="warning">Exploration interrupted. Partial results are retained.</Alert>
      )}
      {record.stop_reason && (
        <Typography>
          {`Ended: ${str(record.stop_reason)}`}
          {record.explanation ? ` — ${str(record.explanation)}` : ""}
        </Typography>
      )}
      {record.interruptions?.map((item, index) => (
        <Typography key={index} color="warning.main">
          Interrupted · {shown(item)}
        </Typography>
      ))}
      {!!pending?.length && <Typography sx={quiet}>{`Pending work: ${pending.join(", ")}`}</Typography>}
      {!pending && !record.ended_at && record.phase !== "interrupted" && (
        <Typography sx={quiet}>Pending work is unknown.</Typography>
      )}
      <Typography sx={quiet}>{`Scope: ${str(mandate.scope)}`}</Typography>
      {record.mandate.objective && (
        <Typography
          sx={quiet}
        >{`Objective: ${record.mandate.objective.sense} ${named(rubric, record.mandate.objective.summary_id)}`}</Typography>
      )}
      {conditions.map((condition, index) => (
        <Typography key={index} sx={quiet}>{`Condition ${index + 1}: ${conditionText(condition, rubric)}`}</Typography>
      ))}
      {record.baseline && (
        <Box>
          <Typography variant="subtitle2">{`Baseline · run ${str(asRecord(record.baseline).run)}`}</Typography>
          {record.baseline.evidence?.map((each, index) => (
            <Evidence key={index} evidence={each} rubric={rubric} />
          ))}
        </Box>
      )}
      {record.attainment && (
        <Typography variant="subtitle2">
          Target met on try {record.attainment.try_number} · {record.attainment.assessment.at}
        </Typography>
      )}
      {record.last_assessment?.at && (
        <Interpretation a={record.last_assessment} title="Latest assessment" rubric={rubric} />
      )}
      {Array.isArray(record.limitations) && record.limitations.length > 0 && (
        <Typography sx={quiet}>{`Limitations: ${(record.limitations as unknown[]).map(shown).join("; ")}`}</Typography>
      )}
    </Box>
  );
}

/** One attempt: the proposal, the change actually made, the original lesson and dated reassessments in order. */
function TrialDetails({
  each,
  change,
  status,
  rubric,
}: {
  each: Schema["Try"];
  change?: Change;
  status: string;
  rubric?: Schema["Rubric"];
}) {
  const assessments = [...(each.assessments ?? [])].sort((a, b) => a.at.localeCompare(b.at));
  const made = !each.change
    ? "none"
    : change
      ? change.diff?.map((delta) => `${delta.action} ${delta.path}`).join(", ") || "no file differences recorded"
      : null;
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.5 }}>
      <Typography variant="caption">
        {status}
        {each.basis ? ` · from ${each.basis}` : ""}
      </Typography>
      <Typography
        sx={{ ...quiet, whiteSpace: "pre-wrap" }}
      >{`Proposal: ${each.prescription || "none recorded"}`}</Typography>
      {each.reason && <Typography sx={quiet}>{`Reason: ${each.reason}`}</Typography>}
      {made !== null && <Typography sx={quiet}>{`Actual change: ${made}`}</Typography>}
      {(each.diagnostics ?? []).map((diagnostic, index) => (
        <Typography key={index} color="error" variant="caption">
          {"field" in diagnostic
            ? `${diagnostic.field} · ${diagnostic.message}`
            : "run" in diagnostic
              ? `Cause recorded in run ${diagnostic.run}`
              : diagnostic.message}
        </Typography>
      ))}
      {each.lesson && <Typography sx={quiet}>{`Original lesson: ${each.lesson}`}</Typography>}
      {assessments.map((item, index) => (
        <Interpretation
          key={item.at}
          a={item}
          title={index === 0 ? "Original assessment" : "Reassessment"}
          rubric={rubric}
        />
      ))}
    </Box>
  );
}

/** One try of a group: its change with the ordinary evidence card, adoption and a way to locate it. */
function GroupTryRow({
  props,
  group,
  attempt,
  expanded,
  onLocate,
}: {
  props: Props;
  group: Schema["ExplorationGroup"];
  attempt: Schema["GroupTry"];
  expanded: boolean;
  onLocate: () => void;
}) {
  const { number, change: id, linked } = attempt;
  const { state, act, busy, tab } = props;
  const change = state.changes.find((each) => each.id === id);
  const chosen = group.adopted === id;
  const record = state.optimus?.records.find((each) => each.id === group.search);
  const trial = record?.tries?.find((each) => each.number === number);
  const active = state.optimus?.activity?.find((item) => item.id === group.search);
  const live = Boolean(active);

  const [failure, setFailure] = useState<string | null>(null);
  const perform = async (action: "adopt" | "open") => {
    setFailure(null);
    try {
      if (action === "adopt") await act("adopt", { id: group.search, tab: tab.id, change: id });
      else await act("open", { tip: id, from: tab.id });
    } catch (error) {
      setFailure(error instanceof Error ? error.message : "The action failed.");
    }
  };
  return (
    <Box
      tabIndex={-1}
      id={linked ? undefined : `change-${id}`}
      sx={{
        p: 1,
        border: 1,
        borderColor: chosen ? "primary.main" : "divider",
        borderRadius: 1,
        display: "flex",
        flexDirection: "column",
        gap: 0.5,
      }}
    >
      <Box sx={{ display: "flex", gap: 1, alignItems: "center", flexWrap: "wrap" }}>
        <Typography sx={{ fontWeight: 600 }}>{`Try ${number}`}</Typography>
        {chosen && <Chip size="small" color="primary" label="Adopted" />}
        {linked && !chosen && (
          <Typography noWrap sx={quiet}>
            {change ? cardTitle(change) : id}
          </Typography>
        )}
        <Box sx={{ flex: 1 }} />
        {linked && <Chip size="small" label="Linked result" />}
        <Button size="small" color="inherit" disabled={busy || !change?.eligible} onClick={() => perform("open")}>
          {`New branch from try ${number}`}
        </Button>
        <Button size="small" color="inherit" onClick={onLocate}>{`Locate try ${number}`}</Button>
        {!live &&
          group.finished &&
          !group.adopted &&
          !group.dismissed &&
          change?.eligible &&
          change.outcome === "completed" && (
            <Button size="small" variant="outlined" disabled={busy} onClick={() => perform("adopt")}>
              {`Adopt try ${number}`}
            </Button>
          )}
      </Box>
      {failure && (
        <Typography role="alert" color="error" variant="caption">
          {failure}
        </Typography>
      )}
      {!change && <Typography sx={quiet}>This change is not listed yet. Its details appear when it is.</Typography>}
      {change && (!linked || chosen) && (
        <EvidenceCard state={state} act={act} busy={busy} saveDraft={props.saveDraft} change={change} tab={tab} />
      )}
      {trial && record && expanded && (
        <TrialDetails
          each={trial}
          change={change}
          status={statusOf(trial, record, active)}
          rubric={trial.rubric ?? record.mandate.rubric}
        />
      )}
    </Box>
  );
}

/** One exploration group inline in its branch: tries oldest first, collapsed to the choice once adopted or dismissed. */
export function ExplorationCard({
  state,
  act,
  busy,
  saveDraft,
  tab,
  group,
  target,
  onJump,
}: Props & { target?: string | null; group: Schema["ExplorationGroup"]; onJump: (id: string) => void }) {
  const decided = Boolean(group.adopted) || group.dismissed;
  const [showAll, setExpanded] = useState(false);
  const expanded = !decided || showAll;
  if (!expanded && target && group.tries.some((each) => !each.linked && each.change === target)) setExpanded(true);
  const [failure, setFailure] = useState<string | null>(null);
  const live = state.optimus?.activity?.find((each) => each.id === group.search);
  const report = state.optimus?.records.find((each) => each.id === group.search);
  const stopping = live?.state === "stopping";
  const props: Props = { state, act, busy, saveDraft, tab };
  // Refused attempts have no change, so the report's numbering orders them among the linked ones.
  const numbers = [
    ...new Set([...group.tries.map((each) => each.number), ...(report?.tries ?? []).map((each) => each.number)]),
  ].sort((a, b) => a - b);
  const visible = expanded
    ? numbers
    : group.tries.filter((each) => each.change === group.adopted).map((each) => each.number);
  const [reusing, setReusing] = useState(false);
  const reusable = Boolean(
    (report?.ended_at || report?.phase === "interrupted") && !live && state.optimus?.description,
  );
  const decide = async (action: "dismiss" | "stop_search") => {
    setFailure(null);
    try {
      if (action === "dismiss") await act("dismiss", { id: group.search, tab: tab.id });
      else await act("stop_search", { id: group.search });
    } catch (error) {
      setFailure(error instanceof Error ? error.message : "The action failed.");
    }
  };
  const locate = (id: string) => {
    setExpanded(true);
    onJump(id);
  };
  const adopted = group.tries.find((each) => each.change === group.adopted);
  const count = `${numbers.length} ${numbers.length === 1 ? "try" : "tries"}`;
  return (
    <Box
      component="section"
      aria-label={`Exploration ${group.search}`}
      sx={{ ...panel, display: "flex", flexDirection: "column", gap: 1, py: 1.25 }}
    >
      <Box sx={{ display: "flex", gap: 1, alignItems: "center", flexWrap: "wrap" }}>
        <Typography noWrap title={report?.mandate.goal} sx={{ fontWeight: 600, maxWidth: "100%" }}>
          {report?.mandate.goal || `Exploration ${group.search}`}
        </Typography>
        {live && (
          <Chip size="small" color="primary" label={`${str(live.state)}${live.phase ? ` · ${str(live.phase)}` : ""}`} />
        )}
        <Chip
          size="small"
          variant="outlined"
          label={
            group.dismissed
              ? "Dismissed"
              : adopted
                ? `Adopted try ${adopted.number}`
                : group.adopted
                  ? "Adopted"
                  : group.finished
                    ? "Choose a result"
                    : "Awaiting completion"
          }
        />
        <Typography sx={quiet}>{count}</Typography>
        <Box sx={{ flex: 1 }} />
        {decided && (
          <Button size="small" color="inherit" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
            {expanded ? "Collapse" : `Show ${count}`}
          </Button>
        )}
        {reusable && expanded && !reusing && (
          <Button size="small" color="inherit" variant="outlined" disabled={busy} onClick={() => setReusing(true)}>
            New exploration from these settings
          </Button>
        )}
        {live && !stopping && (
          <Button size="small" color="warning" variant="outlined" onClick={() => decide("stop_search")}>
            Stop
          </Button>
        )}
        {stopping && (
          <Button size="small" color="warning" variant="outlined" disabled>
            Stopping…
          </Button>
        )}
        {!decided && !live && group.finished && (
          <Button size="small" color="inherit" disabled={busy} onClick={() => decide("dismiss")}>
            Dismiss
          </Button>
        )}
      </Box>
      {failure && (
        <Typography role="alert" color="error" variant="caption">
          {failure}
        </Typography>
      )}
      {group.dismissed && !expanded && (
        <Typography sx={quiet}>
          Dismissed. Work continues from the basis before this search. The tries stay inspectable.
        </Typography>
      )}
      {group.dismissed &&
        !expanded &&
        group.tries.map((each) => (
          <Button
            key={each.number}
            size="small"
            color="inherit"
            sx={{ alignSelf: "flex-start" }}
            onClick={() => locate(each.change)}
          >{`Try ${each.number} · ${each.change}`}</Button>
        ))}
      {group.adopted && !adopted && !expanded && <Typography sx={quiet}>{`Adopted ${group.adopted}`}</Typography>}
      {!report && <Typography sx={quiet}>Report detail is unavailable until Optimus can be read again.</Typography>}
      {reusing && report && (
        <Box sx={{ ...panel, py: 1.25 }}>
          <MandateForm {...props} initial={report.mandate} onDone={() => setReusing(false)} />
        </Box>
      )}
      {visible.map((number) => {
        const attempt = group.tries.find((each) => each.number === number);
        const trial = report?.tries?.find((each) => each.number === number);
        if (attempt)
          return (
            <GroupTryRow
              key={`${number}-${attempt.change === group.adopted}`}
              expanded={expanded}
              props={props}
              group={group}
              attempt={attempt}
              onLocate={() => locate(attempt.change)}
            />
          );
        // Refused, or not yet linked: no change card exists, so the record alone describes it.
        return trial && report ? (
          <Box
            key={number}
            component="section"
            aria-label={`Try ${number}`}
            sx={{ p: 1, border: 1, borderColor: "divider", borderRadius: 1 }}
          >
            <Typography sx={{ fontWeight: 600 }}>{`Try ${number}`}</Typography>
            <TrialDetails
              each={trial}
              change={state.changes.find((each) => each.id === trial.change)}
              status={statusOf(trial, report, live)}
              rubric={trial.rubric ?? report.mandate.rubric}
            />
          </Box>
        ) : null;
      })}
      {report && expanded && <Report record={report} live={live} />}
      {group.follow_up && <Typography sx={quiet}>{`Continued as ${group.follow_up}`}</Typography>}
    </Box>
  );
}

/** T6: a compact Explore launcher. Searches themselves appear inline in their branch as exploration cards. */
export function Experiments(props: Props) {
  const optimus = props.state.optimus;
  const [creating, setCreating] = useState(false);
  if (!optimus) return null;
  const problemText = typeof optimus.error === "string" ? optimus.error : null;
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
      {problemText && (
        <Alert severity="warning">
          {optimus.stale ? `Showing the last known explorations; they may be out of date. ${problemText}` : problemText}
        </Alert>
      )}
      {creating ? (
        <Box sx={{ ...panel, py: 1.25 }}>
          <MandateForm {...props} onDone={() => setCreating(false)} />
        </Box>
      ) : (
        optimus.description && (
          <Box>
            <Button
              size="small"
              variant="outlined"
              color="inherit"
              disabled={props.busy}
              onClick={() => setCreating(true)}
            >
              Explore
            </Button>
          </Box>
        )
      )}
    </Box>
  );
}

function Resolve({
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
            <Box component="pre" sx={{ ...mono, maxHeight: 240, overflow: "auto" }}>
              {JSON.stringify(entry, null, 2)}
            </Box>
          </Box>
        ))}
      </Box>
      <Button onClick={keepBoth}>Keep both with distinct names</Button>
      <Button disabled={protectRecipient} onClick={() => onResolve({ questions: [], summaries: [] }, [])}>
        Drop both
      </Button>
      <Button onClick={() => onResolve(null, [])}>Keep current checks and conditions</Button>
      {resolved && <Typography sx={quiet}>Criteria resolved for this pair.</Typography>}
    </Section>
  );
}
