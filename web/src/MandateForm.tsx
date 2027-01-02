import { AssignmentCount } from "./useTransfers";
import { useState } from "react";
import { Alert, Box, Button, MenuItem, TextField, Typography } from "@mui/material";
import { type Change, type FieldError, type Json, type Schema, type StudioProps, type Tab, fieldsOf } from "./studio";
import { InputsEditor, Section, str, asRecord, messagesFor, problem } from "./EditFields";
import { changeLabel } from "./TabSidebar";
import { RubricEditor } from "./RubricEditor";
import { SeedEditor } from "./SeedEditor";
import { Resolve, criteria, differ } from "./ResolveCriteria";
import { COMPARATORS, RELATIVES, list, metricLabel, questionLabel, rubricOf } from "./metrics";
import { quiet } from "./theme";

export type Props = StudioProps & { tab: Tab };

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

const describe = (change: Change): string => `${change.id} · ${changeLabel(change)}`;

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

export function MandateForm({
  state,
  act,
  busy,
  tab,
  onDone,
  initial,
  startAt,
}: Props & { startAt?: string; onDone: () => void; initial?: Schema["Mandate"] }) {
  const defaults = asRecord(state.optimus?.description?.defaults);
  const candidates = state.changes.filter((change) => change.eligible);
  const tip = candidates.find((change) => change.id === (startAt ?? tab.tip));
  const [start, setStart] = useState(initial ? (initial.start ?? "") : (tip?.id ?? ""));
  const [donor, setDonor] = useState(initial?.donor ?? "");
  const [references, setReferences] = useState<string[]>(initial?.references ?? []);
  const [pending, count] = useState(0);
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
  const summaryOptions: [string, string][] = summaries.map((id) => [id, metricLabel(basis.rubric, id)]);
  const changeOptions: [string, string][] = candidates.map((change) => [change.id, describe(change)]);
  const set = (patch: Json) => setBasis((current) => ({ ...current, ...patch }));
  const setCondition = (index: number, patch: Json) =>
    setConditions(conditions.map((each, at) => (at === index ? (patch.type ? patch : { ...each, ...patch }) : each)));

  const records = state.optimus?.records ?? [];
  const pairKey = `${start}|${donor}`;
  const recipient = donorChange && startChange && criteria(startChange, records);
  const donorCriteria = donorChange && startChange && criteria(donorChange, records);
  const conflict = recipient && donorCriteria && differ(recipient, donorCriteria);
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
    [
      ...list(asRecord(rubric).questions).map(questionLabel),
      ...list(asRecord(rubric).summaries).map((item) => metricLabel(rubric, str(item.id))),
    ].join(", ") || "none";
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
      <Typography variant="h6" component="h2">
        Explore
      </Typography>
      <Section title="Starting workflow">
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
        {!blocked && (
          <Typography sx={quiet}>
            {continuing ? `Continues ${tab.title}` : "Creates a new branch"} ·{" "}
            {startChange ? describe(startChange) : start || "From scratch"}
          </Typography>
        )}
        {blocked && (
          <Typography role="alert" color="warning.main" sx={quiet}>
            This branch has a draft or other work in progress. Start from an earlier change or from scratch to explore
            on a new branch.
          </Typography>
        )}
      </Section>

      <Section title="Goal and limits">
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

      {conflict && (
        <Resolve
          key={pairKey}
          protectRecipient={protectedStart}
          recipient={recipient}
          donor={donorCriteria}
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
      <Section title="Evaluation">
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

      <Box
        component="details"
        open={errors.some((e) => /^(inputs|execution_inputs|controls)/.test(e.field)) || undefined}
      >
        <Box component="summary" sx={{ cursor: "pointer" }}>
          Files and seeds
        </Box>
        <AssignmentCount.Provider value={count}>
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
            inputs={asRecord(basis.execution_inputs)}
            project={project}
            disabled={busy}
            errors={errors}
            prefix="execution_inputs"
            onChange={(execution_inputs) => set({ execution_inputs })}
          />
        </AssignmentCount.Provider>
        <SeedEditor
          controls={asRecord(basis.controls)}
          proposed={asRecord(startChange?.effective_controls)}
          disabled={busy}
          errors={errors}
          onChange={(controls) => set({ controls })}
        />
      </Box>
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
      <Box
        sx={{
          display: "flex",
          gap: 1,
          justifyContent: "flex-end",
          alignItems: "center",
          position: "sticky",
          bottom: 0,
          bgcolor: "background.paper",
          py: 1,
          zIndex: 2,
        }}
      >
        <Button color="inherit" disabled={busy} onClick={onDone}>
          {tab.draft ? "Back to draft" : "Cancel"}
        </Button>
        <Button
          variant="contained"
          disabled={
            busy ||
            pending > 0 ||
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
        {pending > 0 && <Typography role="status">Waiting for file assignments…</Typography>}
        {unresolved && <Typography sx={quiet}>Resolve the differing criteria first.</Typography>}
      </Box>
    </Box>
  );
}
