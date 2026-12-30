import { useCallback, useEffect, useRef, useState } from "react";
import { Alert, Box, Button, Chip, FormControlLabel, MenuItem, Switch, TextField, Typography } from "@mui/material";
import type { Json, StudioProps, Tab } from "./studio";
import { fileUrl } from "./studio";
import { InputsEditor, PatchEditor, Section, asRecord, messagesFor, problem, type FieldError } from "./EditFields";
import { RubricEditor } from "./RubricEditor";
import { SeedEditor } from "./SeedEditor";
import { mono, panel, quiet } from "./theme";

const KINDS: [string, string][] = [
  ["instruction", "Instruction"],
  ["edits", "Exact edits"],
  ["import", "Import"],
  ["candidate", "Publish candidate"],
];

const fieldsOf = (error: unknown): FieldError[] => {
  const fields = (error as { fields?: FieldError[] } | null)?.fields;
  if (Array.isArray(fields) && fields.length > 0) return fields;
  return [{ field: "request", message: error instanceof Error ? error.message : "The request was refused." }];
};

const DEFAULT_EXECUTION: Json = { count: 1, inputs: {}, scoring: "original" };
const EMPTY_RUBRIC: Json = { questions: [], summaries: [] };

/** The draft of one tab as a form: construction source, execution, controls and rubric, saved as typed and approved on submit. */
export function DraftEditor({ state, act, busy, tab }: StudioProps & { tab: Tab }) {
  const [draft, setDraft] = useState<Json>(tab.draft ?? {});
  const [errors, setErrors] = useState<FieldError[]>([]);
  const [patchInvalid, setPatchInvalid] = useState(false);
  const [working, setWorking] = useState(false);
  const [uploadFailure, setUploadFailure] = useState<string | null>(null);
  const draftRef = useRef<Json>(draft);
  const dirty = useRef(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const tabId = tab.id;

  // Adopt a draft changed elsewhere (refresh, review) unless typing is unsaved.
  const incoming = JSON.stringify(tab.draft ?? null);
  useEffect(() => {
    if (dirty.current || tab.draft === null) return;
    draftRef.current = tab.draft;
    setDraft(tab.draft);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [incoming, tabId]);

  const flush = useCallback(async (): Promise<boolean> => {
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = null;
    if (!dirty.current) return true;
    dirty.current = false;
    try {
      await act("save", { tab: tabId, draft: draftRef.current });
      return true;
    } catch (error) {
      setErrors(fieldsOf(error));
      return false;
    }
  }, [act, tabId]);

  // Settle pending edits when the form goes away.
  useEffect(
    () => () => {
      if (dirty.current) void flush();
    },
    [flush],
  );

  if (!tab.draft) return null;

  const locked = busy || working || tab.replying || tab.pending !== null;
  const source = asRecord(draft.source);
  const kind = String(source.kind ?? "instruction");
  const review = draft.review ? asRecord(draft.review) : null;
  const parent = typeof draft.parent === "string" ? draft.parent : null;
  const parentChange = parent ? state.changes.find((each) => each.id === parent) : undefined;
  const execution: Json | null = draft.execution ? asRecord(draft.execution) : null;
  const handleNeeded = kind === "import" || kind === "candidate";
  const prepareSource = asRecord(draft.prepare_source);
  const sourcePath = typeof prepareSource.path === "string" ? prepareSource.path : "";

  const update = (patch: Json) => {
    const next = { ...draftRef.current, ...patch };
    draftRef.current = next;
    dirty.current = true;
    setDraft(next);
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = setTimeout(() => void flush(), 700);
  };
  const updateSource = (patch: Json) => update({ source: { ...asRecord(draftRef.current.source), ...patch } });
  const setKind = (next: string) => {
    const base: Json = { kind: next };
    if (next === "instruction") base.instruction = typeof source.instruction === "string" ? source.instruction : "";
    if (next === "edits") base.edits = Array.isArray(source.edits) ? source.edits : [];
    if (next === "import" || next === "candidate") base.handle = review?.handle ?? source.handle ?? null;
    const patch: Json = { source: base };
    if (next === "import") Object.assign(patch, { parent: null, references: [], execution: null });
    if (next === "candidate" && !draftRef.current.execution) patch.execution = { ...DEFAULT_EXECUTION };
    update(patch);
  };
  const setExecution = (patch: Json) => update({ execution: { ...DEFAULT_EXECUTION, ...asRecord(draftRef.current.execution), ...patch } });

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
      if (!(await flush())) return;
      await act("prepare", { tab: tabId, path });
    });
  const submit = () =>
    run(async () => {
      if (patchInvalid) {
        setErrors([{ field: "source.edits", message: "The JSON Patch is not valid JSON yet." }]);
        return;
      }
      if (!(await flush())) return;
      await act("submit", { tab: tabId });
    });
  const cancel = () =>
    run(async () => {
      if (timer.current !== null) clearTimeout(timer.current);
      dirty.current = false;
      await act("cancel", { tab: tabId });
    });

  const proposed = asRecord(review?.controls);
  const diff: Json[] = Array.isArray(review?.diff) ? (review?.diff as Json[]) : [];
  const issues: FieldError[] = Array.isArray(review?.unresolved) ? (review?.unresolved as FieldError[]) : [];
  // Adapter suggestions are not operator decisions. Show a blank selection until confirmed.
  const pendingPolicies = new Set<string>();
  const unresolved = issues.filter(issue => {
    const index = /^controls\.randomness\.(\d+)\.policy$/.exec(issue.field)?.[1];
    if (index === undefined) return true;
    const suggestion = proposed.randomness?.[index];
    const path = suggestion?.path;
    const row = (draft.controls?.randomness ?? []).find((r:Json)=>r.path===path);
    if (row?.policy && (row.policy!==suggestion?.policy || draft.confirmed?.[path]===review?.handle || draft.retry_of)) return false;
    pendingPolicies.add(path);
    return true;
  });
  const warnings: string[] = Array.isArray(review?.warnings) ? (review?.warnings as string[]) : [];
  const handled = review !== null && typeof review.handle === "string" && review.handle !== "";
  const sourceChanged=Boolean(review&&draft.reviewed_source&&draft.reviewed_source.path!==sourcePath&&(draft.reviewed_source.path||sourcePath));
  const canApprove = !sourceChanged && !locked && (!handleNeeded || handled) && pendingPolicies.size === 0;
  const requestErrors = errors;

  return (
    <Box component="form" aria-label="Draft" onSubmit={(event) => event.preventDefault()} sx={{ ...panel, display: "flex", flexDirection: "column", gap: 2.5 }}>
      <input
        ref={picker}
        type="file"
        hidden
        onChange={async (event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (!file) return;
          try {
            setUploadFailure(null);
            const body = new FormData();
            body.append("file", file);
            const response = await fetch("/api/upload", { method: "POST", body });
            if (!response.ok) throw new Error(`Upload failed (${response.status}).`);
            const result = (await response.json()) as { path: string };
            await prepare(result.path);
          } catch (error) {
            setUploadFailure(error instanceof Error ? error.message : "Upload failed.");
          }
        }}
      />

      <Box sx={{ display: "flex", gap: 1, alignItems: "center", flexWrap: "wrap" }}>
        <TextField select size="small" label="Source" value={kind} disabled={locked||handleNeeded} onChange={(event) => setKind(event.target.value)} sx={{ width: 190 }}>
          {KINDS.filter(([id])=>id===kind||id==="instruction"||id==="edits").map(([value, label]) => (
            <MenuItem key={value} value={value}>
              {label}
            </MenuItem>
          ))}
        </TextField>
        <Chip size="small" variant="outlined" label={parent ? `Parent ${parent}` : "No parent"} />
        {typeof draft.retry_of === "string" && <Chip size="small" variant="outlined" label={`Retry of ${draft.retry_of}`} />}
        {typeof draft.workspace === "string" && <Chip size="small" variant="outlined" label={`Workspace ${draft.workspace}`} />}
        {tab.pending && <Typography sx={quiet}>{tab.pending}</Typography>}
      </Box>
      {parent && <Typography sx={quiet}>The parent is fixed for this draft. Start another draft to build on a different change.</Typography>}
      {messagesFor(errors, "parent").map((message) => (
        <Typography key={message} color="error" variant="caption">
          {message}
        </Typography>
      ))}

      {kind === "instruction" && (
        <TextField
          label="Instruction"
          multiline
          minRows={3}
          value={String(source.instruction ?? "")}
          disabled={locked}
          {...problem(errors, "source.instruction")}
          onChange={(event) => updateSource({ instruction: event.target.value })}
        />
      )}

      {kind === "edits" && (
        <PatchEditor
          edits={source.edits}
          artifactText={parentChange?.artifact_text ?? null}
          disabled={locked}
          errors={errors}
          onChange={(edits) => updateSource({ edits })}
          onInvalid={setPatchInvalid}
        />
      )}

      {handleNeeded && (
        <Section title={kind === "import" ? "Import" : "Candidate"} note={kind === "import" ? "A saved workflow captured for review. An import never executes." : "A reviewed workflow published with a fresh execution."}>
          <Box sx={{ display: "flex", gap: 1, alignItems: "flex-start", flexWrap: "wrap" }}>
            <TextField
              size="small"
              label="Source path"
              value={sourcePath}
              disabled={locked}
              {...problem(errors, "source")}
              onChange={(event) => update({ prepare_source: { path: event.target.value } })}
              sx={{ flex: 1, minWidth: 260 }}
              slotProps={{ htmlInput: { style: { ...mono } } }}
            />
            <Button variant="outlined" color="inherit" disabled={locked} onClick={() => picker.current?.click()}>
              Upload file
            </Button>
            <Button variant="outlined" color="inherit" disabled={locked || (sourcePath === "" && typeof prepareSource.submission_of !== "string")} onClick={() => void prepare(sourcePath)}>
              {review ? "Refresh review" : "Review"}
            </Button>
          </Box>
          {typeof prepareSource.submission_of === "string" && <Typography sx={quiet}>{`From submission ${prepareSource.submission_of}`}</Typography>}
          {uploadFailure && (
            <Typography color="error" variant="caption">
              {uploadFailure}
            </Typography>
          )}
          {sourceChanged&&<Alert severity="info">Refresh to review the new source before approval.</Alert>}
          {!review && <Typography sx={quiet}>Nothing reviewed yet. Review captures the source; later edits to the file do not change it until you refresh.</Typography>}
        </Section>
      )}

      {review && (
        <Section title="Review" note="What approval will publish, against the fixed parent. Refresh deliberately to capture the source again.">
          {typeof review.artifact === "string" && (
            <Typography sx={quiet}>
              {"Captured "}
              <Box component="a" href={fileUrl(review.artifact)} target="_blank" rel="noreferrer" sx={{ color: "primary.main", ...mono }}>
                {review.artifact}
              </Box>
            </Typography>
          )}
          {!handled && <Alert severity="warning">This review has no usable capture. Fix the problems below and refresh.</Alert>}
          {unresolved.map((each) => (
            <Alert key={`${each.field}${each.message}`} severity="warning">{`${each.field}: ${each.message}`}</Alert>
          ))}
          {warnings.map((warning) => (
            <Alert key={warning} severity="info">
              {warning}
            </Alert>
          ))}
          {diff.length === 0 ? (
            <Typography sx={quiet}>No file differences from the parent.</Typography>
          ) : (
            diff.map((delta, index) => (
              <Box key={index}>
                <Typography sx={{ ...mono }}>{`${String(delta.action)} ${String(delta.path)}`}</Typography>
                {typeof delta.patch === "string" && (
                  <Box component="pre" sx={{ ...mono, m: 0, mt: 0.5, p: 1, maxHeight: 240, overflow: "auto", bgcolor: "background.default", borderRadius: 1 }}>
                    {delta.patch}
                  </Box>
                )}
              </Box>
            ))
          )}
          {Array.isArray(review.companions) && (review.companions as Json[]).length > 0 && (
            <Typography sx={quiet}>{`Companions: ${(review.companions as Json[]).map((c) => `${String(c.role)} ${String(c.path)}`).join(", ")}`}</Typography>
          )}
          {Object.keys(asRecord(review.limitations)).length > 0 || (Array.isArray(review.limitations) && review.limitations.length > 0) ? (
            <Typography sx={quiet}>{`Limitations: ${JSON.stringify(review.limitations)}`}</Typography>
          ) : null}
        </Section>
      )}

      {kind!=="import"&&<TextField select label="References" size="small" disabled={locked}
       value={draft.references??[]} slotProps={{select:{multiple:true}}}
       onChange={event=>update({references:typeof event.target.value==="string"?event.target.value.split(","):event.target.value})}
       {...problem(errors,"references")}>
        {state.changes.filter(c=>c.eligible&&c.id!==parent).map(c=><MenuItem key={c.id} value={c.id}>{c.summary||c.id}</MenuItem>)}
      </TextField>}
      <TextField label="Context" multiline minRows={2} value={String(draft.context ?? "")} disabled={locked} {...problem(errors, "context")} onChange={(event) => update({ context: event.target.value })} />
      <TextField label="Summary" multiline value={String(draft.summary ?? "")} disabled={locked} {...problem(errors, "summary")} onChange={(event) => update({ summary: event.target.value })} />

      <InputsEditor title="Inputs" note="Material for construction." inputs={asRecord(draft.inputs)} disabled={locked} errors={errors} prefix="inputs" onChange={(inputs) => update({ inputs })} />

      <SeedEditor captured={handleNeeded} pending={pendingPolicies} controls={asRecord(draft.controls)} proposed={proposed} disabled={locked} errors={errors} onChange={(controls,path) => update({ controls, ...(path ? {confirmed:{...draft.confirmed,[path]:review?.handle}} : {}) })} />

      <Section title="Execution" note={kind === "import" ? "An import never executes." : kind === "candidate" ? "Publication runs the candidate fresh." : undefined}>
        <FormControlLabel
          label="Execute after construction"
          control={<Switch checked={execution !== null && kind !== "import"} disabled={locked || kind === "import"} onChange={(event) => update({ execution: event.target.checked ? { ...DEFAULT_EXECUTION } : null })} />}
        />
        {execution !== null && kind !== "import" && (
          <>
            <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap" }}>
              <TextField
                size="small"
                type="number"
                label="Draws"
                value={typeof execution.count === "number" ? String(execution.count) : ""}
                disabled={locked}
                {...problem(errors, "execution.count")}
                onChange={(event) => setExecution({ count: Math.max(1, Math.floor(Number(event.target.value) || 1)) })}
                slotProps={{ htmlInput: { min: 1, step: 1 } }}
                sx={{ width: 120 }}
              />
              <TextField
                select
                size="small"
                label="Scoring"
                value={typeof execution.scoring === "string" ? execution.scoring : "custom"}
                disabled={locked}
                {...problem(errors, "execution.scoring")}
                onChange={(event) => setExecution({ scoring: event.target.value === "custom" ? { ...EMPTY_RUBRIC } : event.target.value })}
                sx={{ width: 170 }}
              >
                <MenuItem value="original">Original rubric</MenuItem>
                <MenuItem value="none">No scoring</MenuItem>
                <MenuItem value="custom">Custom rubric</MenuItem>
              </TextField>
            </Box>
            {typeof execution.scoring === "object" && execution.scoring !== null && (
              <RubricEditor measurements={state.description.measurements} rubric={asRecord(execution.scoring)} prefix="execution.scoring" disabled={locked} errors={errors} onChange={(scoring) => setExecution({ scoring })} />
            )}
            <InputsEditor title="Execution inputs" note="Data bound for each draw." inputs={asRecord(execution.inputs)} disabled={locked} errors={errors} prefix="execution.inputs" onChange={(inputs) => setExecution({ inputs })} />
          </>
        )}
      </Section>

      <Section title="Rubric" note="Questions asked of the results and the summaries that reduce their answers.">
        <RubricEditor measurements={state.description.measurements} rubric={asRecord(draft.rubric ?? EMPTY_RUBRIC)} disabled={locked} errors={errors} onChange={(rubric) => update({ rubric })} />
      </Section>

      <details>
        <summary>Review complete request, defaults and limits</summary>
        <Box component="pre" sx={{...mono,whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{JSON.stringify({request:draft,defaults:state.project?.defaults,limits:state.limits,adapter:state.description},null,2)}</Box>
      </details>
      {requestErrors.map((each) => (
        <Alert key={`${each.field}${each.message}`} severity="error">
          {each.field === "request" ? each.message : `${each.field}: ${each.message}`}
        </Alert>
      ))}

      <Box sx={{ display: "flex", gap: 1, justifyContent: "flex-end" }}>
        <Button color="inherit" disabled={busy || working} onClick={() => void cancel()}>
          Cancel
        </Button>
        <Button variant="contained" disabled={!canApprove} onClick={() => void submit()}>
          Approve &amp; Go
        </Button>
      </Box>
    </Box>
  );
}
