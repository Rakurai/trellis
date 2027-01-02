import ExpandMore from "@mui/icons-material/ExpandMore";
import ChevronRight from "@mui/icons-material/ChevronRight";
import Add from "@mui/icons-material/Add";
import PlayArrowOutlined from "@mui/icons-material/PlayArrowOutlined";
import CasinoOutlined from "@mui/icons-material/CasinoOutlined";
import Checklist from "@mui/icons-material/Checklist";
import { AssignmentCount, useTransfers } from "./useTransfers";
import { useRef, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  MenuItem,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from "@mui/material";
import type { Change, Draft, FieldError, Schema, StudioProps, Tab } from "./studio";
import { fieldsOf, useFileUrl, upload } from "./studio";
import { SAVE_DELAY, useDraftPersistence, type SaveState, type Settle } from "./useDraftPersistence";
import {
  InputsEditor,
  PatchEditor,
  Section,
  asList,
  asRecord,
  blankInputs,
  messagesFor,
  problem,
  str,
  withPaths,
  refPaths,
} from "./EditFields";
import { expectedOutputs, ImageSlots, MediaSavers, mediaSlots } from "./ImageSlots";
import { RubricEditor } from "./RubricEditor";
import { metricLabel } from "./metrics";
import { changeLabel } from "./TabSidebar";
import { SeedEditor } from "./SeedEditor";
import { correctionLabel, diagnosticMessage, failureEvidence, stable } from "./RunEvidence";
import { stringifyExact } from "./numbers";
import { ScalarEditor } from "./ScalarEditor";
import { ApprovalReview, LockPanel, inputNames, renderSources, type Summary } from "./DraftReview";
import { renderBlock, singleDraw } from "./draws";
import { mono, panel, quiet } from "./theme";

export { SAVE_DELAY };

const KINDS: [string, string][] = [
  ["instruction", "Instruction"],
  ["edits", "Exact edits"],
  ["import", "Import"],
  ["candidate", "Publish candidate"],
];

type Source = Schema["DraftSource"];
type Execution = Schema["DraftExecution"];
type Rubric = Schema["DraftRubric"];

const DEFAULT_EXECUTION: Execution = {
  count: 1,
  inputs: {},
  scoring: "original",
};
const EMPTY_RUBRIC: Rubric = { questions: [], summaries: [] };

const SAVE_LABEL: Record<SaveState, string> = {
  saved: "Saved",
  saving: "Saving…",
  unsaved: "Not saved",
};

function buildInputs(draft: Draft) {
  return { ...asRecord(draft.review?.inputs), ...draft.inputs };
}

function RepairContext({ change }: { change: Change }) {
  const source = change.submission.source;
  const edits = asList(source?.edits);
  const intent = str(source?.instruction) || (edits.length ? `${edits.length} exact edit${edits.length === 1 ? "" : "s"}` : "");
  const { diagnostics, cause } = failureEvidence(change);
  const preview = { display: "-webkit-box", WebkitBoxOrient: "vertical", WebkitLineClamp: 2, overflow: "hidden" };

  return (
    <Box sx={{ ...quiet, overflowWrap: "anywhere" }}>
      <Box sx={preview}><strong>Fix this</strong> · {cause ? diagnosticMessage(cause) : "No cause recorded"}</Box>
      <Box>Use the retained workflow “{changeLabel(change)}”. Describe how to correct it in the new instruction.</Box>
      {intent && <Box sx={preview}>Intended edit: {intent}</Box>}
      <Box component="details">
        <Box component="summary" sx={{ cursor: "pointer" }}>Repair details</Box>
        Failed change {change.id}
        <Box sx={{ whiteSpace: "pre-wrap" }}>{edits.length ? stringifyExact(edits, 2) : intent}</Box>
        {change.corrections?.map(correction => (
          <Box key={correction.number}>
            {correctionLabel(correction)}
            {[correction.cause, ...correction.additional_causes ?? []].map((item, index) =>
              <Box key={index}>{diagnosticMessage(item)}</Box>)}
          </Box>
        ))}
        {diagnostics.map((item, index) => (
          <Box key={index} sx={{ ...mono, whiteSpace: "pre-wrap" }}>{stringifyExact(item, 2)}</Box>
        ))}
      </Box>
    </Box>
  );
}

/** Keep the fields mounted while a different group is open, including uploads in flight. */
function Disclosure({
  title,
  icon,
  attention,
  children,
}: {
  title: string;
  icon: React.ReactNode;
  attention: boolean;
  children: React.ReactNode;
}) {
  return (
    <Box
      component="details"
      name="draft-options"
      onToggle={(event) => {
        if (event.currentTarget.open) {
          event.currentTarget.parentElement?.scrollIntoView?.({ block: "nearest" });
        }
      }}
      open={attention || undefined}
      onKeyDown={(event) => {
        if (event.key === "Escape" && !event.defaultPrevented && event.currentTarget.open) {
          event.preventDefault();
          event.currentTarget.open = false;
          event.currentTarget.querySelector("summary")?.focus();
        }
      }}
      sx={{
        display: "contents",
        "&[open]::details-content": { order: 1, width: "100%", minWidth: 0 },
        "&[open] > summary": { color: "primary.main", borderColor: "primary.dark" },
      }}
    >
      <Box
        component="summary"
        sx={{
          cursor: "pointer",
          display: "flex",
          gap: 0.5,
          alignItems: "center",
          px: 1,
          py: 0.75,
          border: 1,
          borderColor: "divider",
          borderRadius: 1,
          typography: "body2",
          "&:hover": { bgcolor: "action.hover" },
          "& svg": { fontSize: 17, "@container center (max-width: 660px)": { display: "none" } },
        }}
      >
        {icon}
        {title}
        {attention && <Typography component="span" color="warning.main">!</Typography>}
        <ExpandMore />
      </Box>
      <Box
        sx={{
          display: "flex",
          flexDirection: "column",
          gap: 1.5,
          py: 1.5,
          order: 1,
          width: "100%",
          minWidth: 0,
          maxHeight: "40vh",
          overflow: "auto",
          px: 0.5,
        }}
      >
        {children}
        <Button
          size="small"
          sx={{ alignSelf: "end" }}
          onClick={(event) => {
            const details = event.currentTarget.closest("details");
            if (details) {
              details.open = false;
              details.querySelector("summary")?.focus();
            }
          }}
        >
          Done
        </Button>
      </Box>
    </Box>
  );
}

/** The draft of one tab as a form: construction source, execution, controls and rubric, saved as typed and approved on submit. */
type Registry = { register?: (settle: Settle | null) => void };
export function DraftEditor({ state, act, busy, tab, saveDraft, register }: StudioProps & Registry & { tab: Tab }) {
  const [pending, count] = useState(0);
  if (!tab.draft) return null;
  return (
    <AssignmentCount.Provider value={count}>
      <Editor
        pending={pending}
        key={tab.draft.draft_id}
        initial={tab.draft}
        state={state}
        act={act}
        busy={busy}
        tab={tab}
        saveDraft={saveDraft}
        register={register}
      />
    </AssignmentCount.Provider>
  );
}
function Editor({
  pending,
  state,
  act,
  busy,
  tab,
  saveDraft,
  initial,
  register,
}: StudioProps & Registry & { tab: Tab; pending: number; initial: Draft }) {
  const fileUrl = useFileUrl();
  const [invalidScalar, setInvalidScalar] = useState<string | null>(null);
  const [invalidJson, setPatchInvalid] = useState(false);
  const patchInvalid = invalidJson || !!invalidScalar;
  const [expanded, setExpanded] = useState(true);
  const [working, setWorking] = useState(false);
  // Only a different incoming draft invalidates transfers. Our own autosaves also advance revision.
  const [adoption, setAdoption] = useState(0);
  const [assignmentErrors, setAssignmentErrors] = useState<FieldError[]>([]);
  const [uploadFailure, setUploadFailure] = useState<string | null>(null);
  const [replacing, setReplacing] = useState<string | null>(null);
  const tabId = tab.id;
  const { draft, draftRef, errors, setErrors, saveState, settle, update, close } = useDraftPersistence({
    initial,
    incoming: tab.draft,
    tabId,
    saveDraft,
    blocked: patchInvalid,
    register,
    onAdopt: () => {
      setAdoption(value => value + 1);
      setPatchInvalid(false);
      setInvalidScalar(null);
      setAssignmentErrors([]);
    },
  });
  const picker = useRef<HTMLInputElement>(null);
  const sourceUpload = useTransfers(state.project?.path, adoption);

  if (!tab.draft) return null;

  const locked = busy || working || tab.replying || tab.pending !== null;
  const project = state.project?.path;
  const source = draft.source;
  const kind = source.kind || "instruction";
  const review = draft.review ?? null;
  const parent = typeof draft.parent === "string" ? draft.parent : null;
  const parentChange = parent ? state.changes.find((each) => each.id === parent) : undefined;
  const basis = parentChange ? changeLabel(parentChange) : parent || "No parent";
  const parentArtifact = typeof parentChange?.artifact === "string" ? parentChange.artifact : null;
  const execution = draft.execution ?? null;
  const handleNeeded = kind === "import" || kind === "candidate";
  const prepareSource = asRecord(draft.prepare_source);
  const sourcePath = str(prepareSource.path);

  const updateSource = (patch: Partial<Source>) => update({ source: { ...draftRef.current.source, ...patch } });
  const setKind = (next: string) => {
    const base: Source = { kind: next };
    if (next === "instruction") base.instruction = str(source.instruction);
    if (next === "edits") base.edits = Array.isArray(source.edits) ? source.edits : [];
    if (next === "import" || next === "candidate") base.handle = review?.handle ?? source.handle ?? null;
    const patch: Partial<Draft> = {
      source: base,
      ...(next === "import" ? { parent: null, references: [], execution: null } : {}),
    };
    if (next === "candidate" && !draftRef.current.execution) patch.execution = { ...DEFAULT_EXECUTION };
    update(patch);
  };
  // Switching between describing and exact edits discards what the other mode holds, so a filled source asks first.
  const requestKind = (next: string) => {
    if (next === kind) return;
    const filled = kind === "edits" ? Boolean(source.edits?.length) : str(source.instruction).trim() !== "";
    if (filled) setReplacing(next);
    else setKind(next);
  };
  const setExecution = (patch: Partial<Execution>) =>
    update({
      execution: {
        ...DEFAULT_EXECUTION,
        ...draftRef.current.execution,
        ...patch,
      },
    });
  const lock = draft.lock ?? null;
  // The lock is a record: restoring changes the draft's inputs, overrides, randomness and draws, never the lock.
  const restoreInputs = () => {
    if (!lock) return;
    const holdsExecution = draftRef.current.execution;
    update({
      inputs: { ...lock.prior_inputs },
      ...(holdsExecution
        ? {
            execution: {
              ...DEFAULT_EXECUTION,
              ...draftRef.current.execution,
              inputs: { ...lock.prior_overrides },
            },
          }
        : {}),
    });
  };
  const restoreRandomness = () => {
    if (lock)
      update({
        controls: lock.prior_controls,
        execution: draftRef.current.execution ? { ...draftRef.current.execution, count: lock.prior_count } : null,
      });
  };
  // Ordinary continuations protect what the parent was judged by, unless this restores a request or splits from here with nothing to inherit.
  const emptySplit = tab.basis === parent && !tab.external && !tab.entries?.length;
  const effective = parentChange?.evaluation?.effective ?? parentChange?.rubric;
  const retried = draft.retry_of ? state.changes.find((change) => change.id === draft.retry_of)?.rubric : undefined;
  const inherited = emptySplit
    ? undefined
    : !draft.retry_of
      ? effective
      : retried && {
          questions: effective?.questions?.filter((q) => retried.questions?.some((old) => stable(old) === stable(q))),
          summaries: effective?.summaries?.filter((s) => retried.summaries?.some((old) => stable(old) === stable(s))),
        };
  const missingQuestions =
    inherited?.questions?.filter((q) => !draft.rubric?.questions?.some((item) => item.id === q.id)) ?? [];
  const missingSummaries =
    inherited?.summaries?.filter((s) => !draft.rubric?.summaries?.some((item) => item.id === s.id)) ?? [];
  const missingCriteria = missingQuestions.length + missingSummaries.length > 0;

  const run = async (work: () => Promise<void>) => {
    setWorking(true);
    setErrors([]);
    try {
      await work();
    } catch (error) {
      setErrors(fieldsOf(error));
    } finally {
      setWorking(false);
    }
  };
  const prepare = (path: string) =>
    run(async () => {
      if (path) update({ prepare_source: { path } });
      if (!(await settle())) return;
      const saved = draftRef.current;
      const refresh = saved.review !== null && saved.review !== undefined;
      await act("prepare", {
        tab: tabId,
        path,
        ...(refresh
          ? { draft_id: saved.draft_id, revision: saved.revision }
          : typeof saved.workspace === "string"
            ? { workspace: saved.workspace }
            : {}),
      });
    });

  const proposed = review?.controls ?? parentChange?.effective_controls ?? {};
  const diff = asList(review?.diff).map(asRecord);
  const issues = review?.unresolved ?? [];
  const handled = review !== null && typeof review.handle === "string" && review.handle !== "";
  const proposedRows = asList(proposed.randomness).map(asRecord);
  const confirmed = draft.confirmed ?? {};
  // An adapter suggestion is not a decision, including a suggested "fixed": each stays blocking until the operator picks.
  const pendingPolicies = new Set<string>();
  const unresolved = issues.filter((issue) => {
    const index = /^controls\.randomness\.(\d+)\.policy$/.exec(issue.field)?.[1];
    if (issue.field.startsWith("inputs.")) {
      const value = draft.inputs?.[issue.field.slice(7)];
      return !str(asRecord(value).path).trim();
    }
    if (index === undefined) return true;
    const path = proposedRows[Number(index)]?.path;
    if (typeof path !== "string") return true;
    if (handled && (confirmed[path] === review?.handle || typeof draft.retry_of === "string")) return false;
    pendingPolicies.add(path);
    return true;
  });
  const declaration = review ?? {
    controls: { ...parentChange?.effective_controls, ...draft.controls },
  };
  const slots = mediaSlots(declaration);
  const typed = !!declaration?.controls?.slots?.length;
  const slotNames = slots.map(({ name }) => name);
  const inputNotice = (override: boolean, name: string, failed: boolean) => run(async () => {
    if (!await settle()) return;
    const { draft_id, revision } = draftRef.current;
    await act("input_notice", { tab: tabId, draft_id, revision, name, override, failed });
  });
  const assignment = (override: boolean, name: string, message?: string) => {
    const field = (override ? "execution.inputs." : "inputs.") + name;
    setAssignmentErrors(held => [
      ...held.filter(issue => issue.field !== field),
      ...(message ? [{ field, message }] : []),
    ]);
    if (message) void inputNotice(override, name, true);
  };
  const buildAssignment = (name: string, message?: string) => assignment(false, name, message);
  const renderAssignment = (name: string, message?: string) => assignment(true, name, message);
  // Assigning a file answers whatever the service last objected to about that input.
  const assignFile = (override: boolean, name: string, path: string, from?: string) => {
    const current = override ? draftRef.current.execution?.inputs : draftRef.current.inputs;
    if (from) {
      const build = buildInputs(draftRef.current);
      if (Array.isArray(build[from]) || refPaths(build[from])[0] !== path) {
        assignment(override, name, "The source changed. Choose the file again.");
        return;
      }
    }
    assignment(override, name);
    const field = `${override ? "execution." : ""}inputs.${name}`;
    setErrors((held) => held.filter((each) => each.field !== field && !each.field.startsWith(`${field}.`)));
    const inputs = withPaths(current ?? {}, name, path ? [path] : []);
    if (!override) {
      // Move an unused attachment, but leave other declared bindings intact.
      const loose = Object.keys(inputs).filter((key) =>
        !slotNames.includes(key) && !Array.isArray(inputs[key]) && refPaths(inputs[key])[0] === path,
      );
      const moved = from ?? (loose.length === 1 && path ? loose[0] : undefined);
      if (moved && !slotNames.includes(moved)) delete inputs[moved];
    }
    if (stable(current ?? {}) !== stable(inputs)) {
      if (override) setExecution({ inputs });
      else update({ inputs });
    }
    // A save only clears notices for bindings whose value changed.
    const notices = override ? tab.failed_overrides : tab.failed_inputs;
    if (stable(current?.[name]) === stable(inputs[name]) &&
        (notices?.includes(name) || assignmentErrors.some(error => error.field === field))) {
      void inputNotice(override, name, false);
    }
  };
  const warnings = (review?.warnings ?? []).filter((warning) =>
    !issues.some((issue) => issue.field.startsWith("inputs.") && issue.message === warning),
  );
  const companions = asList(review?.companions).map(asRecord);
  const references = companions.filter((item) => item.role === "reference_image");
  const reviewedPath = str(asRecord(draft.reviewed_source).path);
  const sourceChanged = Boolean(
    review &&
    draft.reviewed_source &&
    asRecord(draft.reviewed_source).path !== sourcePath &&
    (asRecord(draft.reviewed_source).path || sourcePath),
  );
  const missing = [
    ...blankInputs(draft.inputs ?? {}, "inputs"),
    ...(execution !== null && kind !== "import" ? blankInputs(execution.inputs ?? {}, "execution.inputs") : []),
  ];
  const shown = [...errors, ...missing];
  // A published candidate always runs fresh against the reviewed rubric.
  const candidate = kind === "candidate";
  const candidateReady = !candidate || (execution !== null && execution.scoring === "original");
  const evaluationWarning = draft.retry_of ? null : parentChange?.evaluation?.warning;
  const needsSource = kind === "edits" ? !source.edits?.length : kind === "instruction" && !source.instruction?.trim();
  const single = singleDraw(draft);
  const draws = execution === null || kind === "import" ? 0 : single ? 1 : Math.max(1, Number(execution.count) || 1);
  const awaitingComfyUI = draws > 0 && renderBlock(state);
  const canApprove =
    pending === 0 &&
    !awaitingComfyUI &&
    !missingCriteria &&
    !needsSource &&
    !evaluationWarning &&
    candidateReady &&
    !sourceChanged &&
    !locked &&
    !patchInvalid &&
    missing.length === 0 &&
    (!handleNeeded || handled) &&
    unresolved.length === 0;

  const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;
  const scoring =
    draws === 0
      ? "Nothing is run or scored"
      : execution?.scoring === "original"
        ? "Workflow checks"
        : execution?.scoring === "none"
          ? "No scoring"
          : `Run only, ${plural(asList(asRecord(execution?.scoring).questions).length, "question")}`;
  const invalid: FieldError[] = [...unresolved, ...shown];
  const addProblem = (field: string, message: string) => invalid.push({ field, message });
  if (missingCriteria) addProblem("rubric", "Include the newly approved criteria or open a new branch.");
  if (invalidScalar) addProblem("scalar", "Correct or revert the exact value at " + invalidScalar);
  if (invalidJson) addProblem("source.edits", "The JSON Patch is not valid JSON yet.");
  if (needsSource) {
    if (kind === "edits") addProblem("source.edits", "Make an exact edit.");
    else addProblem("source.instruction", "Describe your change.");
  }
  if (sourceChanged) addProblem("source", "Refresh to review the new source before approval.");
  if (handleNeeded && !handled) addProblem("source", "The source has no usable capture.");
  if (!candidateReady)
    addProblem(execution ? "execution.scoring" : "execution", "A candidate must be scored with the reviewed rubric.");

  const has = (...prefixes: string[]) =>
    invalid.some(({ field }) => prefixes.some((prefix) => field === prefix || field.startsWith(`${prefix}.`)));
  const renderInputs = execution?.inputs ?? {};
  const bindings = buildInputs(draft);
  const failedAssignments = [false, true].flatMap(override => {
    const prefix = override ? "execution.inputs." : "inputs.";
    const names = override ? tab.failed_overrides : tab.failed_inputs;
    const saved = override ? tab.draft?.execution?.inputs : tab.draft?.inputs;
    const current = override ? renderInputs : draft.inputs ?? {};
    return [...new Set([
      ...names ?? [],
      ...assignmentErrors.filter(item => item.field.startsWith(prefix)).map(item => item.field.slice(prefix.length)),
    ])].flatMap(name => {
      const field = prefix + name;
      const error = assignmentErrors.find(item => item.field === field);
      if (!error && stable(saved?.[name]) !== stable(current[name])) return [];
      return [{ override, field, name, message: error?.message ?? "File assignment failed." }];
    });
  });
  const loaders = slots.filter((slot) => slot.nodes.length).map((slot) => slot.name);
  const sources = renderSources(loaders, bindings, renderInputs, kind === "instruction");
  const unbound = (inputs: typeof bindings) =>
    Object.fromEntries(Object.entries(inputs).filter(([name]) => !loaders.includes(name)));
  const buildOnly = unbound(bindings);
  const requested = unbound(renderInputs);
  const outputs = draws ? expectedOutputs(declaration, kind === "instruction") : "";
  const files = new Set(
    [bindings, renderInputs].flatMap((inputs) =>
      Object.values(inputs).flatMap((value) =>
        [value]
          .flat()
          .map((ref) => str(asRecord(ref).path).trim())
          .filter(Boolean),
      ),
    ),
  );
  const build = parent ? `Build from ${basis}` : "Build a new workflow";
  const owner = parent && [...(state.tabs ?? []), ...(state.archived ?? [])].find((branch) =>
    branch.entries?.some((entry) => "change" in entry
      ? entry.change === parent || entry.prior.includes(parent)
      : entry.tries.some((attempt) => !attempt.linked && attempt.change === parent)));
  const summary: Summary = {
    branch: tab.title || "Untitled branch",
    basis: parent ? (
      <Button size="small" onClick={() => void run(() => act("open", { tip: parent }))}>
        {owner && owner.id !== tab.id ? (owner.title || "Untitled branch") + " · " : ""}{basis}
      </Button>
    ) : "No parent",
    captured: asRecord(review?.inputs),
    render: draws ? sources : "",
    outputs,
    source: KINDS.find(([id]) => id === kind)?.[1] ?? kind,
    locked: lock ? [lock.sample, lock.run, lock.output].join(" · ") : "",
    inputs: draft.inputs ?? {},
    overrides: renderInputs,
    controls: draft.controls ?? {},
    changes:
      kind === "edits"
        ? stringifyExact(source.edits)
        : handleNeeded
          ? plural(diff.length, "file difference")
          : str(source.instruction).trim() || "No instruction yet",
    samples: draws === 0 ? "None" : `${plural(draws, "sample")}${single ? ", fixed" : ""}`,
    scoring:
      execution?.scoring === "original" && draws
        ? plural(asList(draft.rubric?.questions).length, "workflow check")
        : scoring,
    consequence:
      kind === "import"
        ? "Approval captures the import without running it"
        : draws > 0
          ? `${build} and render ${plural(draws, "sample")}`
          : `${build} without running`,
    invalid,
    warnings: [...new Set([...warnings, ...(evaluationWarning ? [evaluationWarning] : [])])],
  };
  const approveLabel =
    kind === "import"
      ? "Approve import"
      : candidate
        ? "Approve & publish"
        : draws > 0
          ? `Approve & run ${plural(draws, "sample")}`
          : "Approve & build";

  const submit = () => {
    if (!canApprove) return;
    return run(async () => {
      if (!(await settle())) return;
      await act("submit", { tab: tabId, draft: draftRef.current });
    });
  };
  const fork = () =>
    run(async () => {
      if (patchInvalid) {
        setErrors([
          {
            field: "source.edits",
            message: "The JSON Patch is not valid JSON yet.",
          },
        ]);
        return;
      }
      if (!(await settle())) return;
      const saved = draftRef.current;
      await act("fork_draft", {
        tab: tabId,
        draft_id: saved.draft_id,
        revision: saved.revision,
      });
    });
  const cancel = () =>
    run(async () => {
      const { idle, reopen } = close();
      try {
        await idle();
        const current = draftRef.current;
        await act("cancel", {
          tab: tabId,
          draft_id: current.draft_id,
          revision: current.revision,
        });
      } catch (error) {
        reopen();
        throw error;
      }
    });

  // Field errors appear beside their field; only the rest get a banner.
  const inline = (field: string): boolean => {
    const under = (prefix: string) =>
      field === prefix || field.startsWith(`${prefix}.`) || field.startsWith(`${prefix}[`);
    if (
      [
        "parent",
        "context",
        "summary",
        "controls",
        "rubric",
        "inputs",
        "execution.count",
        "execution.scoring",
        "execution.inputs",
      ].some(under)
    )
      return true;
    if (kind !== "import" && under("references")) return true;
    if (kind === "instruction") return under("source.instruction");
    if (kind === "edits") return under("source.edits");
    if (handleNeeded && under("source")) return true;
    return false;
  };
  const banner = shown.filter((each) => !inline(each.field));

  return (
    <Box
      component="form"
      aria-label="Draft"
      id="draft-slot"
      tabIndex={-1}
      onSubmit={(event) => event.preventDefault()}
      sx={{ ...panel, borderColor: "primary.dark", display: "flex", flexDirection: "column", gap: 1.25 }}
    >
      <input
        ref={picker}
        type="file"
        hidden
        onChange={async (event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (!file) return;
          const finish = sourceUpload.replace();
          try {
            setUploadFailure(null);
            const uploaded = await upload(file, project);
            if (finish()) await prepare(uploaded.path);
          } catch (error) {
            if (finish())
              setUploadFailure(error instanceof Error ? error.message : "Upload failed.");
          }
        }}
      />

      <Box sx={{ display: "flex", gap: 1, alignItems: "center", flexWrap: "wrap" }}>
        <IconButton
          size="small"
          aria-label={expanded ? "Collapse draft" : "Expand draft"}
          aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? <ExpandMore fontSize="small" /> : <ChevronRight fontSize="small" />}
        </IconButton>
        <Typography variant="subtitle2" color="primary">
          Draft
        </Typography>
        <Typography noWrap sx={{ ...quiet, minWidth: 0, maxWidth: "22%" }}>
          {tab.title}
        </Typography>
        {parent && (
          <Button
            color="inherit"
            size="small"
            sx={{ minWidth: 0, maxWidth: "30%" }}
            onClick={() => void run(() => act("open", { tip: parent }))}
          >
            <Typography noWrap sx={quiet}>
              From {basis}
            </Typography>
          </Button>
        )}
        {typeof draft.retry_of === "string" && (
          <Chip size="small" variant="outlined" label={`Retry of ${draft.retry_of}`} />
        )}
        {typeof draft.workspace === "string" && (
          <Chip size="small" variant="outlined" label={`Workspace ${draft.workspace}`} />
        )}

        {tab.pending && <Typography sx={quiet}>{tab.pending}</Typography>}
        <Typography role="status" sx={{ ...quiet, flex: 1 }}>
          {SAVE_LABEL[saveState]}
        </Typography>
        {saveState === "unsaved" && errors.length > 0 && (
          <Button size="small" disabled={locked || patchInvalid} onClick={() => void settle()}>
            Retry save
          </Button>
        )}
        {expanded &&
          (handleNeeded ? (
            <Chip size="small" label={summary.source} />
          ) : (
            <ToggleButtonGroup
              exclusive
              size="small"
              aria-label="Source"
              value={kind}
              disabled={locked || patchInvalid}
              onChange={(_, next: string | null) => next && requestKind(next)}
            >
              <ToggleButton value="instruction">Describe</ToggleButton>
              <ToggleButton value="edits">Exact edit</ToggleButton>
            </ToggleButtonGroup>
          ))}
      </Box>
      <Box sx={{ display: expanded ? "flex" : "none", flexDirection: "column", gap: 1 }}>
        <Box>
          <Box sx={{ display: "flex", flexDirection: "column", gap: 1, minWidth: 0 }}>
            <TextField
              variant="standard"
              placeholder="Name this change"
              value={str(draft.summary)}
              disabled={locked}
              {...problem(shown, "summary")}
              onChange={(event) => update({ summary: event.target.value })}
              slotProps={{
                htmlInput: { "aria-label": "Summary" },
                input: { disableUnderline: true, sx: { typography: "h6" } },
              }}
            />
            {typeof draft.workspace === "string" && tab.parent_tab && (
              <Alert severity="info">
                {`This review is on branch ${tab.title}, a separate branch based on ${basis}, the workspace's original basis. Approving publishes here and leaves the other branch unchanged.`}
              </Alert>
            )}
            {messagesFor(shown, "parent").map((message) => (
              <Typography key={message} color="error" variant="caption">
                {message}
              </Typography>
            ))}

            {draft.retry_of && (
              <Typography sx={quiet}>
                Original request and overrides restored for editing. The failed attempt stays in place until approval is accepted.
              </Typography>
            )}
            {(parentChange?.outcome === "failed" || parentChange?.outcome === "stopped" || parentChange?.interrupted) && !draft.retry_of && !handleNeeded && (
              <RepairContext change={parentChange} />
            )}

            {kind === "instruction" && (
              <TextField
                variant="standard"
                placeholder="Describe the change…"
                multiline
                minRows={2}
                maxRows={6}
                slotProps={{
                  htmlInput: { "aria-label": "Instruction" },
                  input: { disableUnderline: true, sx: { typography: "body1" } },
                }}
                value={str(source.instruction)}
                disabled={locked}
                {...problem(invalid, "source.instruction")}
                onChange={(event) => updateSource({ instruction: event.target.value })}
              />
            )}

            {kind === "edits" && (
              <ScalarEditor
                project={project}
                change={parent}
                edits={source.edits}
                invalid={invalidScalar}
                onInvalid={setInvalidScalar}
                disabled={locked || invalidJson}
                onChange={(edits) => updateSource({ edits })}
              />
            )}
            {kind === "edits" && (
              <PatchEditor
                edits={source.edits}
                artifact={parentArtifact}
                project={project}
                disabled={locked || !!invalidScalar}
                errors={shown}
                onChange={(edits) => updateSource({ edits })}
                onInvalid={setPatchInvalid}
              />
            )}

            {handleNeeded && (
              <Section
                title={kind === "import" ? "Import" : "Candidate"}
                note={
                  kind === "import"
                    ? "A saved workflow captured for review. An import never executes."
                    : "A reviewed workflow published with a fresh execution."
                }
              >
                <Box
                  sx={{
                    display: "flex",
                    gap: 1,
                    alignItems: "flex-start",
                    flexWrap: "wrap",
                  }}
                >
                  <TextField
                    size="small"
                    label="Source path"
                    value={sourcePath}
                    disabled={locked || !!draft.workspace}
                    {...problem(shown, "source")}
                    onChange={(event) => {
                      sourceUpload.cancel();
                      update({ prepare_source: { path: event.target.value } });
                    }}
                    sx={{ flex: 1, minWidth: 260 }}
                    slotProps={{ htmlInput: { style: { ...mono } } }}
                  />
                  {!draft.workspace && (
                    <Button
                      variant="outlined"
                      color="inherit"
                      disabled={locked}
                      onClick={() => picker.current?.click()}
                    >
                      Upload file
                    </Button>
                  )}
                  <Button
                    variant="outlined"
                    color="inherit"
                    disabled={locked || (sourcePath === "" && typeof prepareSource.submission_of !== "string")}
                    onClick={() => {
                      sourceUpload.cancel();
                      void prepare(sourcePath);
                    }}
                  >
                    {review ? "Refresh review" : "Review"}
                  </Button>
                </Box>
                {typeof prepareSource.submission_of === "string" && (
                  <Typography sx={quiet}>{`From submission ${prepareSource.submission_of}`}</Typography>
                )}
                {uploadFailure && (
                  <Typography color="error" variant="caption">
                    {uploadFailure}
                  </Typography>
                )}
                {sourceChanged && <Alert severity="info">Refresh to review the new source before approval.</Alert>}
                {!review && (
                  <Typography sx={quiet}>
                    Nothing reviewed yet. Review captures the source; later edits to the file do not change it until you
                    refresh.
                  </Typography>
                )}
              </Section>
            )}

            {review && (
              <Section
                title="Review"
                note="What approval will publish, against the fixed parent. Refresh deliberately to capture the source again."
              >
                {typeof review.artifact === "string" && (
                  <Typography sx={quiet}>
                    {"Captured "}
                    <Box
                      component="a"
                      href={fileUrl(review.artifact)}
                      target="_blank"
                      rel="noreferrer"
                      sx={{ color: "primary.main", ...mono }}
                    >
                      {review.artifact}
                    </Box>
                  </Typography>
                )}
                <Typography sx={quiet}>
                  {`Capture ${review.handle ?? "unavailable"} · source ${reviewedPath || sourcePath || "unknown"} · parent ${parent ? `${basis} · ${parent}` : "none"}`}
                </Typography>
                {references.map((item) => (
                  <Box key={str(item.path)} sx={{ display: "flex", gap: 1, alignItems: "center" }}>
                    <Box component="a" href={fileUrl(str(item.path))} target="_blank" rel="noreferrer">
                      <Box
                        component="img"
                        src={fileUrl(str(item.path))}
                        alt="Reference preview"
                        sx={{
                          display: "block",
                          maxWidth: 160,
                          maxHeight: 96,
                          objectFit: "contain",
                          borderRadius: 1,
                        }}
                      />
                    </Box>
                    <Typography sx={quiet}>
                      The preview you chose. It stays unchanged beside the fresh results and is never scored.
                    </Typography>
                  </Box>
                ))}
                {!handled && (
                  <Alert severity="warning">
                    This review has no usable capture. Fix the problems below and refresh.{" "}
                    {draft.workspace && "Or cancel this review and choose the saved workflow or another preview."}
                  </Alert>
                )}
                {unresolved.map((each) => (
                  <Alert
                    key={`${each.field}${each.message}`}
                    severity="warning"
                  >{`${each.field}: ${each.message}`}</Alert>
                ))}
                {warnings.map((warning) => (
                  <Alert key={warning} severity="info">
                    {warning}
                  </Alert>
                ))}
                {diff.length > 0 && (
                  <Typography sx={quiet}>
                    Differences that only change how images are saved, previewed or routed are operational, not creative
                    edits. The rest is the actual change from the parent.
                  </Typography>
                )}
                {diff.length === 0 ? (
                  <Typography sx={quiet}>No file differences from the parent.</Typography>
                ) : (
                  diff.map((delta, index) => (
                    <Box key={index}>
                      <Typography sx={{ ...mono }}>{`${str(delta.action)} ${str(delta.path)}`}</Typography>
                      {typeof delta.patch === "string" && (
                        <Box
                          component="pre"
                          sx={{
                            ...mono,
                            m: 0,
                            mt: 0.5,
                            p: 1,
                            maxHeight: 240,
                            overflow: "auto",
                            bgcolor: "background.default",
                            borderRadius: 1,
                          }}
                        >
                          {delta.patch}
                        </Box>
                      )}
                    </Box>
                  ))
                )}
                {companions.length > references.length && (
                  <Typography sx={quiet}>{`Companions: ${companions
                    .filter((item) => item.role !== "reference_image")
                    .map((item) => `${str(item.role)} ${str(item.path)}`)
                    .join(", ")}`}</Typography>
                )}
                {Object.keys(asRecord(review.limitations)).length > 0 || asList(review.limitations).length > 0 ? (
                  <Typography sx={quiet}>{`Limitations: ${JSON.stringify(review.limitations)}`}</Typography>
                ) : null}
              </Section>
            )}

            {lock && (
              <LockPanel
                lock={lock}
                inputs={draft.inputs ?? {}}
                overrides={execution?.inputs ?? {}}
                controls={draft.controls ?? {}}
                disabled={locked}
                onRestoreInputs={restoreInputs}
                onRestoreRandomness={restoreRandomness}
              />
            )}
          </Box>
          <Box sx={{ typography: "body2", overflowWrap: "anywhere", my: 0.5 }}>
            {draws ? (
              <>
                <Typography variant="body2" noWrap title={sources}>
                  <output aria-label="Render sources">{sources}</output>
                  {Object.keys(buildOnly).length > 0 && ` · Build inputs · ${inputNames(buildOnly, true)}`}
                  {Object.keys(requested).length > 0 && ` · Requested overrides without a loader · ${inputNames(requested, true)}`}
                </Typography>
                {summary.samples} · Expected outputs per sample · <output aria-label="Expected outputs per sample">{outputs}</output>
              </>
            ) : (
              <Typography variant="body2" noWrap>
                {kind === "import" ? "Import only" : "Build only"} · No render
                {files.size > 0 && ` · Build inputs · ${inputNames(bindings, true)}`}
              </Typography>
            )}
          </Box>
          <Box
            sx={{
              display: "flex",
              flexWrap: "wrap",
              alignItems: "center",
              gap: 1,
              py: 0.5,
              scrollMarginBottom: 84,
              "&:has(> details[open])": { alignContent: "start", minHeight: "calc(40vh + 76px)" },
            }}
          >
            <Disclosure
              title={["Files", files.size].filter(Boolean).join(" · ")}
              icon={<Add />}
              attention={has("inputs", "references", "context", "execution.inputs")}
            >
              <Typography sx={quiet}>To reuse an output, select it in history, then choose it here for the named input. Selection alone leaves the workflow unchanged.</Typography>
              {slots.length > 0 && (
                <ImageSlots
                  key={JSON.stringify([tabId, review?.handle])}
                  adoption={adoption}
                  slots={slots}
                  inputs={draft.inputs ?? {}}
                  captured={asRecord(review?.inputs)}
                  project={project}
                  disabled={locked}
                  errors={invalid}
                  onAssignment={buildAssignment}
                  onAssign={(...args) => assignFile(false, ...args)}
                />
              )}
              <MediaSavers review={declaration} inherited={kind === "instruction"} />
              <InputsEditor
                adoption={adoption}
                title="Build inputs"
                inputs={draft.inputs ?? {}}
                hidden={slotNames}
                project={project}
                disabled={locked}
                errors={shown.filter((each) => !slotNames.some((name) => messagesFor([each], `inputs.${name}`).length))}
                prefix="inputs"
                onAssignment={buildAssignment}
                onChange={(inputs) => update({ inputs })}
              />
              {execution && kind !== "import" && (
                <Box
                  component="details"
                  open={Object.keys(renderInputs).length > 0 || has("execution.inputs") || undefined}
                >
                  <Box component="summary" sx={{ cursor: "pointer" }}>
                    Override inputs for this render
                  </Box>
                  {typed && <ImageSlots override key={JSON.stringify([tabId, review?.handle])}
                    adoption={adoption} slots={slots} inputs={renderInputs}
                    captured={bindings} project={project} disabled={locked}
                    onAssignment={renderAssignment} errors={invalid} onAssign={(...args) => assignFile(true, ...args)} />}
                  <InputsEditor
                    adoption={adoption}
                    hidden={typed ? slotNames : []}
                    title="Render overrides"
                    inputs={execution.inputs ?? {}}
                    project={project}
                    disabled={locked}
                    errors={shown}
                    prefix="execution.inputs"
                    onAssignment={renderAssignment}
                    onChange={(inputs) => setExecution({ inputs })}
                  />
                </Box>
              )}
              <Box component="details" open={has("context", "references") || undefined}>
                <Box component="summary" sx={{ cursor: "pointer" }}>
                  Context and workflow references
                </Box>
                <Box sx={{ display: "grid", gap: 1, pt: 1 }}>
                  <TextField
                    label="Context"
                    multiline
                    minRows={1}
                    value={str(draft.context)}
                    disabled={locked}
                    {...problem(shown, "context")}
                    onChange={(event) => update({ context: event.target.value })}
                  />

                  {kind !== "import" &&
                    (state.changes.some((c) => c.eligible && c.id !== parent) ||
                      asList(draft.references).length > 0 ||
                      has("references")) && (
                      <TextField
                        select
                        label="References"
                        size="small"
                        disabled={locked}
                        value={asList(draft.references).map(String)}
                        slotProps={{ select: { multiple: true } }}
                        onChange={(event) =>
                          update({
                            references:
                              typeof event.target.value === "string"
                                ? event.target.value.split(",")
                                : event.target.value,
                          })
                        }
                        {...problem(shown, "references")}
                      >
                        {state.changes
                          .filter((c) => c.eligible && c.id !== parent)
                          .map((c) => (
                            <MenuItem key={c.id} value={c.id}>
                              {changeLabel(c)}
                            </MenuItem>
                          ))}
                      </TextField>
                    )}
                </Box>
              </Box>
            </Disclosure>

            <Disclosure
              title={draws === 0 ? "Build only" : plural(draws, "sample")}
              icon={<PlayArrowOutlined />}
              attention={has("execution.count") || invalid.some((e) => e.field === "execution")}
            >
              {candidate && execution === null && (
                <Alert
                  severity="warning"
                  action={
                    <Button
                      color="inherit"
                      size="small"
                      disabled={locked}
                      onClick={() => update({ execution: { ...DEFAULT_EXECUTION } })}
                    >
                      Execute fresh
                    </Button>
                  }
                >
                  Publishing a candidate requires a fresh execution.
                </Alert>
              )}
              <Section
                field="execution"
                title="Execution"
                note={
                  kind === "import"
                    ? "An import never executes."
                    : kind === "candidate"
                      ? "Publication runs the candidate fresh."
                      : undefined
                }
              >
                {kind !== "import" && !candidate && (
                  <ToggleButtonGroup
                    exclusive
                    size="small"
                    aria-label="After approval"
                    value={execution ? "render" : "build"}
                    disabled={locked}
                    onChange={(_, next: string | null) => {
                      if (next) update({ execution: next === "render" ? { ...DEFAULT_EXECUTION } : null });
                    }}
                  >
                    <ToggleButton value="build">Build only</ToggleButton>
                    <ToggleButton value="render">Build and render</ToggleButton>
                  </ToggleButtonGroup>
                )}
                {execution !== null && kind !== "import" && (
                  <TextField
                    size="small"
                    type="number"
                    label="Samples"
                    value={single ? "1" : typeof execution.count === "number" ? String(execution.count) : ""}
                    disabled={locked || single}
                    {...problem(shown, "execution.count")}
                    onChange={(event) =>
                      setExecution({
                        count: Math.max(1, Math.floor(Number(event.target.value) || 1)),
                      })
                    }
                    slotProps={{ htmlInput: { min: 1, step: 1 } }}
                    sx={{ width: 120 }}
                  />
                )}
              </Section>
            </Disclosure>

            <Disclosure
              title={["Seeds", asList(draft.controls?.randomness).length].filter(Boolean).join(" · ")}
              icon={<CasinoOutlined />}
              attention={has("controls") || pendingPolicies.size > 0}
            >
              <SeedEditor
                samples={draws}
                captured={handleNeeded}
                pending={pendingPolicies}
                controls={draft.controls ?? {}}
                proposed={proposed}
                disabled={locked}
                errors={shown}
                onChange={(controls, path) =>
                  update({
                    controls,
                    ...(path !== undefined
                      ? {
                          confirmed: {
                            ...draftRef.current.confirmed,
                            [path]: review?.handle ?? null,
                          },
                        }
                      : {}),
                  })
                }
              />
            </Disclosure>
            <Disclosure
              title={["Evaluation", draft.rubric?.questions?.length].filter(Boolean).join(" · ")}
              icon={<Checklist />}
              attention={missingCriteria || has("rubric", "execution.scoring")}
            >
              {execution && kind !== "import" && (
                <Box sx={{ display: "grid", gap: 1 }} data-field="execution.scoring">
                  <TextField
                    select
                    size="small"
                    label="Scoring for this run"
                    value={typeof execution.scoring === "string" ? execution.scoring : "custom"}
                    disabled={locked || candidate}
                    {...(typeof execution.scoring === "string" ? problem(shown, "execution.scoring") : {})}
                    onChange={(event) =>
                      setExecution({
                        scoring: event.target.value === "custom" ? { ...EMPTY_RUBRIC } : event.target.value,
                      })
                    }
                    sx={{ width: 230 }}
                  >
                    <MenuItem value="original">Workflow checks</MenuItem>
                    <MenuItem value="none">No scoring</MenuItem>
                    <MenuItem value="custom">Run only</MenuItem>
                  </TextField>

                  {candidate && execution.scoring !== "original" && (
                    <Alert
                      severity="warning"
                      action={
                        <Button
                          color="inherit"
                          size="small"
                          disabled={locked}
                          onClick={() => setExecution({ scoring: "original" })}
                        >
                          Use reviewed rubric
                        </Button>
                      }
                    >
                      A candidate must be scored with the reviewed rubric.
                    </Alert>
                  )}
                  {typeof execution.scoring === "object" && (
                    <Section title="Checks for this run only">
                      <RubricEditor
                        methods={state.description.methods}
                        changes={state.changes}
                        rubric={execution.scoring}
                        prefix="execution.scoring"
                        project={project}
                        disabled={locked}
                        errors={shown}
                        onChange={(scoring) => setExecution({ scoring })}
                      />
                    </Section>
                  )}
                </Box>
              )}
              <Section field="rubric" title={`Workflow checks${inherited ? " from " + basis : ""}`}>
                {missingCriteria && (
                  <Alert
                    severity="warning"
                    action={
                      <Button
                        disabled={locked}
                        onClick={() =>
                          update({
                            rubric: {
                              questions: [...(draft.rubric?.questions ?? []), ...missingQuestions],
                              summaries: [...(draft.rubric?.summaries ?? []), ...missingSummaries],
                            },
                          })
                        }
                      >
                        Include additions
                      </Button>
                    }
                  >
                    Include the missing checks in this draft, then review and approve.
                    <ul>
                      {missingQuestions.map((q) => <li key={q.id}>{q.text || q.id}</li>)}
                      {missingSummaries.map((s) => <li key={s.id}>Summary · {metricLabel(inherited, s.id)}</li>)}
                    </ul>
                  </Alert>
                )}
                {inherited && (
                  <Box
                    sx={{
                      display: "flex",
                      gap: 1,
                      alignItems: "center",
                      flexWrap: "wrap",
                    }}
                  >
                    <Button
                      size="small"
                      variant="outlined"
                      color="inherit"
                      disabled={locked || patchInvalid}
                      onClick={() => void fork()}
                    >
                      New branch from here
                    </Button>
                    <Typography sx={{ ...quiet, flex: 1, minWidth: 220 }}>
                      Questions and summaries inherited from {basis} are protected here.{" "}
                      {handled
                        ? "Move this captured draft to a new branch to edit inherited criteria."
                        : "Copy this draft to a new branch to edit inherited criteria."}
                    </Typography>
                  </Box>
                )}
                <RubricEditor
                  methods={state.description.methods}
                  changes={state.changes}
                  rubric={draft.rubric ?? EMPTY_RUBRIC}
                  inherited={inherited}
                  project={project}
                  disabled={locked}
                  errors={shown}
                  onChange={(rubric) => update({ rubric })}
                />
              </Section>
            </Disclosure>
          </Box>
        </Box>

        {banner.map((each) => (
          <Alert key={`${each.field}${each.message}`} severity="error">
            {each.field === "request" ? each.message : `${each.field}: ${each.message}`}
          </Alert>
        ))}

        <Box
          sx={{
            display: "flex",
            gap: 1,
            alignItems: "center",
            flexWrap: "wrap",
            position: "sticky",
            bottom: 0,
            bgcolor: "background.paper",
            borderTop: 1,
            borderColor: "divider",
            pt: 1.25,
            zIndex: 2,
          }}
        >
          {failedAssignments.map(({ field, message, name, override }) => {
            const build = refPaths(bindings[name]).filter(Boolean).join(", ");
            const render = refPaths(renderInputs[name]).filter(Boolean).join(", ");
            const dismiss = () => {
              assignment(override, name);
              void inputNotice(override, name, false);
            };
            return <Alert key={field} severity="warning" sx={{ width: "100%", overflowWrap: "anywhere" }}
              action={<Button size="small" disabled={locked} onClick={dismiss}>Dismiss</Button>}>
              {override ? "Render override" : "Build input"} {name} · {message} Current build file · {build || "none"}.
              {render && ` Render override · ${render}.`}
            </Alert>;
          })}
          {pending > 0 && <Typography role="status">Waiting for file assignments…</Typography>}
          <ApprovalReview summary={summary} canApprove={canApprove}>
            {draws > 0 && <MediaSavers review={declaration} inherited={kind === "instruction"} />}
            <details>
              <summary>Review complete request, defaults and limits</summary>
              <Box component="pre" sx={{ ...mono, whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
                {stringifyExact(
                  {
                    request: draft,
                    defaults: state.project?.defaults,
                    limits: state.limits,
                    adapter: state.project?.adapter,
                  },
                  2,
                )}
              </Box>
            </details>
          </ApprovalReview>
          {awaitingComfyUI && (
            <Typography variant="body2" role="status">
              {awaitingComfyUI}
            </Typography>
          )}
          <Button sx={{ ml: "auto" }} color="inherit" disabled={busy || working} onClick={() => void cancel()}>
            Cancel
          </Button>
          <Button variant="contained" disabled={!canApprove} onClick={() => void submit()}>
            {approveLabel}
          </Button>
        </Box>
      </Box>
      <Dialog open={replacing !== null} onClose={() => setReplacing(null)}>
        <DialogTitle>{kind === "edits" ? "Replace exact edits?" : "Replace this instruction?"}</DialogTitle>
        <DialogContent>
          {kind === "edits"
            ? "Writing an instruction removes the current exact edits."
            : "Switching to exact edits removes this instruction."}
        </DialogContent>
        <DialogActions>
          <Button color="inherit" onClick={() => setReplacing(null)}>
            Cancel
          </Button>
          <Button
            variant="contained"
            onClick={() => {
              if (replacing) setKind(replacing);
              setReplacing(null);
            }}
          >
            Replace
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
}
