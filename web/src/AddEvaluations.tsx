import { Alert, Box, Button, TextField, Typography } from "@mui/material";
import { useState } from "react";
import { summaryRows } from "./RunEvidence";
import { RubricEditor } from "./RubricEditor";
import { fieldsOf, type Change, type Schema, type StudioProps, type Tab } from "./studio";
import { quiet } from "./theme";
import { renderBlock, singleRender } from "./draws";

type Rubric = Schema["DraftRubric"];
const line = { fontSize: 13, overflowWrap: "anywhere" } as const;

/** Questions and summaries the proposal has beyond what the change already carries. */
function additions(proposed: Rubric, effective: Rubric) {
  const known = (items: { id: string }[] | undefined) => new Set((items ?? []).map((item) => item.id));
  const questions = known(effective.questions);
  const summaries = known(effective.summaries);
  return {
    questions: (proposed.questions ?? []).filter((item) => !questions.has(item.id)),
    summaries: (proposed.summaries ?? []).filter((item) => !summaries.has(item.id)),
  };
}

type Props = StudioProps & { change: Change; tab: Tab; parent: Change | undefined; idle: boolean; branch: () => void };

/** Leaf-only review of extra evaluation. The effective rubric is protected; only additions are commissioned. */
export function AddEvaluations({ state, act, busy, change, tab, parent, idle, branch }: Props) {
  const evaluation = change.evaluation;
  const pending = evaluation?.pending ?? null;
  const [rubric, setRubric] = useState<Rubric>(pending?.rubric ?? evaluation?.effective ?? {});
  const [count, setCount] = useState(String(pending?.count ?? 1));
  const [accepted, setAccepted] = useState(false);
  const [problem, setProblem] = useState("");
  const [discarded, setDiscarded] = useState(false);
  const [refusal, setRefusal] = useState("");
  if (!evaluation || change.outcome !== "completed") return null;

  const unsuccessful =
    pending && (!pending.run || change.runs.some((run) => run.id === pending.run && run.interrupted));
  const discardRequest = async () => {
    setRefusal("");
    try {
      await act("discard_evaluations", {
        tab: tab.id,
        change: change.id,
        request_id: pending?.request_id ?? null,
        run: pending?.run ?? null,
      });
      setDiscarded(true);
    } catch (error) {
      setRefusal(
        fieldsOf(error)
          .map((item) => item.message)
          .join(" "),
      );
    }
  };
  const discard = unsuccessful && (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.5, alignItems: "start" }}>
      <Typography sx={line}>
        {pending.run && "The first render was interrupted. "}Discarding this request restores ordinary rendering with
        the established checks. Existing evidence stays available.
      </Typography>
      <Button size="small" color="warning" disabled={busy || discarded} onClick={() => void discardRequest()}>
        Discard evaluation request
      </Button>
      {discarded && <Typography sx={quiet}>Discarded. Waiting for the updated evidence.</Typography>}
      {refusal && (
        <Alert severity="error" onClose={() => setRefusal("")}>
          {refusal}
        </Alert>
      )}
    </Box>
  );

  const leaf = tab.tip === change.id;
  const reason = evaluation.blocked ?? (leaf ? null : "A newer workflow follows this one on the branch.");
  if (reason || !idle) {
    return (
      <Box sx={{ display: "flex", flexDirection: "column", gap: 0.5 }}>
        <Typography sx={line}>
          {reason
            ? `Add evaluations unavailable: ${reason}`
            : "Add evaluations unavailable: work on this change is still pending."}
        </Typography>
        {reason && !evaluation.pending?.run && (
          <Button size="small" sx={{ alignSelf: "start" }} disabled={busy} onClick={branch}>
            New branch from here
          </Button>
        )}
        {discard}
      </Box>
    );
  }

  const added = additions(rubric, evaluation.effective);
  const judged = (evaluation.subjects.length ? added.questions : (rubric.questions ?? [])).filter(
    (question) => question.method === "judge",
  );
  const subjects = evaluation.subjects;
  const unrendered = subjects.length === 0;
  const applicable = subjects.filter((subject) => added.questions.some((q) => q.scope === subject.kind));
  const noTarget = !unrendered && added.questions.some((q) => !applicable.some((s) => s.kind === q.scope));
  const single = unrendered && singleRender(change);
  const blocked = unrendered && renderBlock(state);
  const parsed = single ? 1 : Number(count);
  const validCount = !unrendered || (Number.isInteger(parsed) && parsed > 0);
  const nothing = added.questions.length + added.summaries.length === 0;
  const warned = Boolean(evaluation.warning);
  const approved = new Set(evaluation.observations);
  const incidental = change.observations.filter((item) => !item.source_run && !approved.has(item.id));
  const available = new Set(
    summaryRows(parent?.combined)
      .filter((row) => row.result.available)
      .map((row) => row.comparison),
  );
  const comparable = summaryRows(change.combined).some((row) => available.has(row.comparison));

  const submit = async () => {
    setProblem("");
    try {
      await act("add_evaluations", {
        tab: tab.id,
        change: change.id,
        rubric,
        subjects,
        ...(unrendered ? { count: parsed } : {}),
      });
      setAccepted(true);
    } catch (error) {
      setProblem(
        fieldsOf(error)
          .map((item) => `${item.field}: ${item.message}`)
          .join("; "),
      );
    }
  };

  return (
    <Box component="section" aria-label="Add evaluations" sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
      {pending && unrendered && (
        <Alert severity="warning">
          The first execution produced no evaluation. Retry it, adjust the count or correct the additions.
        </Alert>
      )}
      {warned && <Alert severity="warning">{evaluation.warning}</Alert>}
      <Typography sx={quiet}>
        Inherited questions and summaries are protected. Additions are scored on this workflow only; the original rubric
        is kept.
      </Typography>
      <RubricEditor
        methods={state.description.methods}
        changes={state.changes}
        rubric={rubric}
        inherited={evaluation.effective}
        prefix="rubric"
        project={state.project?.path}
        disabled={busy || accepted}
        errors={[]}
        onChange={setRubric}
      />
      <Typography sx={line}>
        {unrendered
          ? `Subjects: none yet. Executing renders ${parsed > 0 ? parsed : "?"} sample(s) and evaluates them.`
          : added.questions.length === 0
            ? "Summaries use existing answers. No render or additional judgment."
            : `Subjects: ${applicable.map((item) => `${item.kind} ${item.id}`).join(", ")}. No render.`}
      </Typography>
      <Typography sx={line}>
        {`New questions ${added.questions.length} · New summaries ${added.summaries.length} · Questions requiring judgment ${judged.length}`}
      </Typography>
      <Typography sx={quiet}>
        {comparable && parent
          ? `Compatible parent summaries are shown below for ${parent.id}. New questions never trigger parent scoring.`
          : "Parent comparison unavailable for current summaries. Parent scoring is never started here."}
      </Typography>

      {evaluation.observations.length > 0 && (
        <Typography sx={quiet}>{`Approved extensions: ${evaluation.observations.join(", ")}`}</Typography>
      )}
      {incidental.length > 0 && (
        <Typography
          sx={quiet}
        >{`Independent observations, not part of this rubric: ${incidental.map((item) => item.id).join(", ")}`}</Typography>
      )}
      <Box sx={{ display: "flex", gap: 1, alignItems: "center", flexWrap: "wrap" }}>
        {unrendered && (
          <TextField
            size="small"
            type="number"
            label="Samples to render"
            value={single ? "1" : count}
            disabled={single}
            error={!validCount}
            onChange={(event) => setCount(event.target.value)}
            slotProps={{ htmlInput: { min: 1, step: 1 } }}
            sx={{ width: 140 }}
          />
        )}
        <Button
          variant="contained"
          size="small"
          disabled={!!blocked || busy || accepted || warned || nothing || !validCount || noTarget}
          onClick={() => void submit()}
        >
          {!unrendered ? "Evaluate additions" : pending ? "Retry first execution" : "Execute with additions"}
        </Button>
        {blocked && <Typography role="status">{blocked}</Typography>}
        {single && <Typography sx={quiet}>One sample because this workflow has no varying seeds.</Typography>}
        {noTarget && <Alert severity="warning">No retained subject matches one of these questions.</Alert>}
        {accepted && <Typography>Accepted. Waiting for the updated evidence.</Typography>}
        {nothing && <Typography sx={quiet}>Add a question or summary first.</Typography>}
      </Box>
      {problem && (
        <Alert severity="error" onClose={() => setProblem("")}>
          {problem}
        </Alert>
      )}
      {discard}
    </Box>
  );
}
