import { Alert, Box, Button, Checkbox, FormControlLabel, TextField, Typography } from "@mui/material";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type DragEvent, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useApi } from "./api/ApiContext";
import { AttachmentThumb } from "./Attachment";
import { type ControlField, complete, controlFields, EDITABLE, edited, type Form, formOf } from "./draftForm";
import { RunRegion } from "./IterationCard";
import { Part } from "./Part";
import { ConditionsEditor } from "./ConditionsEditor";
import { branchesKey, cardsKey, ensureOk, type OpenCard, useAttach, useChangeForm, useItem } from "./queries";
import { RubricEditor } from "./RubricEditor";
import { quiet } from "./theme";

/** What Run calls before it submits: settles the form and answers whether the stored draft is complete and ready to send. */
export type Settle = () => Promise<boolean>;

const pathOf = (value: unknown): string => (typeof value === "string" ? value : JSON.stringify(value));

/** A control holding a list or other structure, edited as JSON; text that does not parse stays as typed and is not saved. */
function JsonControl({ control, value, disabled, error, onCommit, invalidFields }: { invalidFields: Set<string>; control: ControlField; value: unknown; disabled: boolean; error: { error: boolean; helperText?: string }; onCommit: (value: unknown) => void }) {
  const shown = value === undefined ? "" : JSON.stringify(value);
  const [typed, setTyped] = useState(shown);
  const [seen, setSeen] = useState(shown);
  if (seen !== shown) {
    setSeen(shown);
    setTyped(shown);
  }
  let invalid = false;
  if (typed.trim() !== "") {
    try {
      JSON.parse(typed);
    } catch {
      invalid = true;
    }
  }
  useLayoutEffect(() => {
    if (invalid) invalidFields.add(control.name);
    return () => { invalidFields.delete(control.name); };
  }, [invalidFields, invalid, control.name]);
  return (
    <TextField
      size="small"
      multiline
      label={control.label}
      value={typed}
      disabled={disabled || control.fixed}
      error={error.error || invalid}
      helperText={invalid ? "Enter valid JSON." : error.helperText}
      onChange={(event) => setTyped(event.target.value)}
      onBlur={() => {
        if (invalid || typed === shown) return;
        onCommit(typed.trim() === "" ? undefined : (JSON.parse(typed) as unknown));
      }}
      sx={{ maxWidth: 480 }}
    />
  );
}

/** Where an integration comes from: the source iteration's change and results, read from the studio. */
function SourceDetails({ source, item }: { source: string | null; item: ReturnType<typeof useItem> }) {
  if (item.isError) return <Alert severity="error">{item.error.message}</Alert>;
  const found = item.data;
  if (!found || found.kind !== "iteration") return <Typography sx={quiet}>{`Source ${source ?? ""}`}</Typography>;
  return (
    <Part name={`Source ${found.id}`}>
      <Box sx={{ display: "flex", flexDirection: "column", gap: 0.5 }}>
        <Typography sx={quiet}>{`Branch ${found.branch}`}</Typography>
        {found.change?.summary && <Typography variant="body2">{found.change.summary}</Typography>}
        {found.change && (
          <Box component="pre" aria-label="Source change" sx={{ m: 0, fontSize: 12, whiteSpace: "pre-wrap", maxHeight: 240, overflow: "auto" }}>
            {found.change.diff}
          </Box>
        )}
        {found.runs.map((run) => <RunRegion key={run.id} run={run} itemId={found.id} questions={found.questions} />)}
        {(found.combined ?? []).map((each) => (
          <Typography key={each.summary_id} sx={quiet}>{`${each.summary_id}: ${each.value ?? "none"} (${each.available} of ${each.total} available)`}</Typography>
        ))}
        {(found.assessments ?? []).map((each, at) => (
          <Typography key={at} sx={quiet}>{`${JSON.stringify(each.condition)}: ${each.status}. ${each.reason}`}</Typography>
        ))}
      </Box>
    </Part>
  );
}

/** The controls with one typed value set; a blank removes it and a number that does not parse is kept as typed text for Optimus to refuse. */
function nextControls(controls: Form["controls"], name: string, typed: string, numeric: boolean): Form["controls"] {
  const next = { ...controls };
  if (typed === "") delete next[name];
  else next[name] = numeric && !Number.isNaN(Number(typed)) ? Number(typed) : typed;
  return next;
}

/** The change card as a form the operator edits; each save sends the whole draft, and while a reply runs nothing can be edited. */
export function ChangeDraft({ branch, card, locked, register }: { branch: string; card: OpenCard; locked: boolean; register?: (settle: Settle | null) => void }) {
  const api = useApi();
  const queries = useQueryClient();
  const exploring = card.kind !== "change";
  const integrating = card.kind === "integrate";
  const declared = useChangeForm(branch, card.kind, !locked, card.source ?? null);
  const origin = useItem(integrating ? (card.source ?? null) : null);
  const controls = controlFields(declared.data);
  const fileInputs = (declared.data?.inputs ?? []).filter((each) => each.kind === "file");
  const [form, setForm] = useState<Form>(() => formOf(card));
  const stored = JSON.stringify(formOf(card));
  const [sent, setSentState] = useState(stored);
  /** The same value, readable at once by Run, which must not wait for a render to see a save fail. */
  const sentNow = useRef(stored);
  const setSent = (value: string) => {
    sentNow.current = value;
    setSentState(value);
  };
  const storedNow = useRef(stored);
  useLayoutEffect(() => {
    storedNow.current = stored;
    sentNow.current = sent;
  });
  // When what the studio holds changes, the form shows it (React's adjust-state-during-render pattern).
  // A field holding text the studio has not stored keeps it; the others show the studio's, and the kept text is saved once the form is editable.
  const [seen, setSeen] = useState(stored);
  const [pending, setPending] = useState(false);
  if (seen !== stored) {
    const before = JSON.parse(seen) as Form;
    const next = JSON.parse(stored) as Form;
    const keep = (key: (typeof EDITABLE)[number]) =>
      JSON.stringify(form[key]) !== JSON.stringify(before[key]) && JSON.stringify(form[key]) !== JSON.stringify(next[key]);
    const kept = EDITABLE.filter(keep);
    setSeen(stored);
    setSentState(stored);
    setForm({ ...next, ...Object.fromEntries(kept.map((key) => [key, form[key]])) });
    if (kept.length > 0) setPending(true);
  }
  const disabled = locked || card.replying;
  const [attempted, setAttempted] = useState(false);
  /** Names of files uploaded in this view; the studio names them on the card once it has stored the draft. */
  const [uploaded, setUploaded] = useState<Record<string, string>>({});

  /** Every save waits for the one before it, so an older save cannot land after a newer one. */
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const save = useMutation({
    mutationFn: (next: Form) => {
      const sending = JSON.stringify(next);
      const body = edited(next);
      if (!body) return Promise.resolve();
      setSent(sending);
      const run = queue.current
        .catch(() => undefined)
        .then(async () => ensureOk(await api.PUT("/api/project/branches/{branch}/card", { params: { path: { branch } }, body }), "The studio did not save the draft."))
        .catch((error: unknown) => {
          // A failed save leaves the studio holding what it held, so the form counts as unsent again.
          if (sentNow.current === sending) setSent(storedNow.current);
          throw error;
        });
      queue.current = run;
      return run;
    },
    onSettled: () => Promise.all([queries.invalidateQueries({ queryKey: cardsKey(branch) }), queries.invalidateQueries({ queryKey: branchesKey })]),
  });

  const [invalidFields] = useState(() => new Set<string>());
  const latest = useRef({ form });
  useLayoutEffect(() => {
    latest.current = { form };
    register?.(async () => {
      // A save already in flight (a blur's, say) is waited for, not repeated; then anything it did not send is saved.
      await queue.current.catch(() => undefined);
      const current = latest.current.form;
      setAttempted(true);
      if (!complete(current) || invalidFields.size > 0) return false;
      try {
        if (JSON.stringify(current) !== sentNow.current) await save.mutateAsync(current);
        return true;
      } catch {
        return false;
      }
    });
  });
  useEffect(() => () => register?.(null), [register]);

  useEffect(() => {
    if (pending && !disabled && !save.isPending) save.mutate(form, { onSettled: () => setPending(false) });
  }, [pending, disabled, form, save]);

  /** Edit the form in the browser; `now` also saves it, for controls that finish with one action. */
  const edit = (next: Form, now = false) => {
    latest.current = { form: next };
    setForm(next);
    if (now) save.mutate(next);
  };
  /** A field saves when it loses focus, but only if the form differs from the one last sent or read. */
  const saveForm = () => {
    if (!disabled && edited(form) !== null && JSON.stringify(form) !== sent) save.mutate(form);
  };

  const attach = useAttach(branch, (file) => {
    setUploaded((names) => ({ ...names, [file.id]: file.name }));
    const [only, ...more] = fileInputs;
    const current = latest.current.form;
    edit({ ...current, files: [...current.files, { attachment: file.id, input: only && more.length === 0 ? only.name : null }] }, true);
  });
  const upload = (files: Iterable<File>) => [...files].forEach((file) => attach.mutate(file));
  const drop = (event: DragEvent) => {
    event.preventDefault();
    if (!disabled) upload(event.dataTransfer.files);
  };
  const picker = useRef<HTMLInputElement>(null);

  const nameOf = (attachment: string) => card.files.find((file) => file.attachment === attachment)?.name ?? uploaded[attachment] ?? attachment;
  const assign = (index: number, input: string) =>
    edit({ ...form, files: form.files.map((file, at) => (at === index ? { ...file, input: input === "" ? null : input } : file)) }, true);

  // What Optimus said of the last refused change: the fields it names show beside them, and everything shows in the card's answer.
  const named = (...fields: string[]) => (card.refusal?.fields ?? []).filter((each) => fields.includes(each.field)).map((each) => each.message);
  const problem = (corrections: string[], helper?: string) => {
    const lines = [...corrections, ...(helper ? [helper] : [])];
    return { error: corrections.length > 0, helperText: lines.length > 0 ? lines.join(" ") : undefined };
  };
  const missing = (value: string, message: string) => (attempted && value.trim() === "" ? [message] : []);
  const missingCount = form.sample_count === null ? ["Enter a whole number of images, at least 1."] : [];
  const missingTries = form.max_tries === null || form.max_tries < 1 ? ["Enter a whole number of tries, at least 1."] : [];
  const replaced = Object.keys(form.inputs).filter((name) => form.files.some((file) => file.input === name));
  const defaulted = Object.entries(form.inputs);
  const summaryIds = form.summaries.map((each) => String(each.summary_id ?? ""));
  const refusals = card.refusal?.fields ?? [];
  const objective = form.objective;
  const setControl = (control: ControlField, value: unknown) => {
    const next = { ...form.controls };
    if (value === undefined || value === "") delete next[control.name];
    else next[control.name] = value;
    edit({ ...form, controls: next }, true);
  };

  return (
    <Box onDragOver={(event) => event.preventDefault()} onDrop={drop} sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
      {declared.data && Object.keys(declared.data.limits).length > 0 && (
        <Typography sx={quiet}>Limits · {Object.entries(declared.data.limits).map(([key, value]) => `${key.replaceAll("_", " ")} ${String(value)}`).join(" · ")}</Typography>
      )}
      {integrating && <SourceDetails source={card.source ?? null} item={origin} />}
      {exploring ? (
        <>
          <TextField
            label="Goal"
            multiline
            minRows={2}
            size="small"
            value={form.goal}
            disabled={disabled}
            {...problem([...named("goal"), ...missing(form.goal, "Say what the exploration is after.")])}
            onChange={(event) => edit({ ...form, goal: event.target.value })}
            onBlur={saveForm}
          />
          <TextField
            label="Scope"
            multiline
            size="small"
            value={form.scope}
            disabled={disabled}
            {...problem([...named("scope"), ...missing(form.scope, "Say what the exploration may touch.")])}
            onChange={(event) => edit({ ...form, scope: event.target.value })}
            onBlur={saveForm}
          />
          <TextField
            label="Tries"
            type="number"
            size="small"
            value={form.max_tries ?? ""}
            disabled={disabled}
            {...problem([...named("max_tries"), ...missingTries])}
            slotProps={{ htmlInput: { min: 1 } }}
            onChange={(event) => edit({ ...form, max_tries: event.target.value === "" ? null : Number(event.target.value) })}
            onBlur={saveForm}
            sx={{ maxWidth: 240 }}
          />
          <TextField
            label="First idea"
            multiline
            size="small"
            value={form.first_idea ?? ""}
            disabled={disabled}
            {...problem(named("first_idea"), "Optional. A search can start without one.")}
            onChange={(event) => edit({ ...form, first_idea: event.target.value === "" ? null : event.target.value })}
            onBlur={saveForm}
          />
        </>
      ) : (
        <TextField
          label="What to change"
          multiline
          minRows={2}
          size="small"
          value={form.change}
          disabled={disabled}
          {...problem([...named("change", "instruction"), ...missing(form.change, "Say what to change.")])}
          onChange={(event) => edit({ ...form, change: event.target.value })}
          onBlur={saveForm}
        />
      )}
      <TextField
        label="Context"
        multiline
        size="small"
        value={form.context}
        disabled={disabled}
        {...problem(named("context"))}
        onChange={(event) => edit({ ...form, context: event.target.value })}
        onBlur={saveForm}
      />
      <TextField
        label="Image count"
        type="number"
        size="small"
        value={form.sample_count ?? ""}
        disabled={disabled}
        {...problem([...named("sample_count"), ...missingCount])}
        slotProps={{ htmlInput: { min: 1 } }}
        onChange={(event) => edit({ ...form, sample_count: event.target.value === "" ? null : Number(event.target.value) })}
        onBlur={saveForm}
        sx={{ maxWidth: 240 }}
      />
      <Part name="Files">
        <Box sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
          {form.files.length > 0 && (
            <Box component="ul" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: 1 }}>
              {form.files.map((file, index) => {
                const name = nameOf(file.attachment);
                return (
                  <Box component="li" key={file.attachment} sx={{ display: "flex", alignItems: "center", gap: 1.5 }}>
                    <AttachmentThumb id={file.attachment} name={name} />
                    <TextField
                      select
                      label={`Input for ${name}`}
                      size="small"
                      value={file.input ?? ""}
                      disabled={disabled}
                      {...problem(named(`inputs.${file.input ?? ""}`), attempted && file.input === null ? "Choose an input for this file." : undefined)}
                      onChange={(event) => assign(index, event.target.value)}
                      sx={{ minWidth: 240 }}
                      slotProps={{ select: { native: true } }}
                    >
                      <option value="" />
                      {fileInputs.map((each) => (
                        <option key={each.name} value={each.name}>{each.name}</option>
                      ))}
                    </TextField>
                    <Button variant="outlined" color="inherit" disabled={disabled} onClick={() => edit({ ...form, files: form.files.filter((_, at) => at !== index) }, true)}>
                      {`Remove ${name}`}
                    </Button>
                  </Box>
                );
              })}
            </Box>
          )}
          {defaulted.length > 0 && (
            <Box component="ul" aria-label="Inputs from defaults" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: 0.5 }}>
              {defaulted.map(([name, value]) => (
                <Box component="li" key={name} sx={{ display: "flex", alignItems: "center", gap: 1.5 }}>
                  <Typography sx={quiet}>
                    {`${name}: ${(Array.isArray(value) ? value : [value]).map(pathOf).join(", ")}${replaced.includes(name) ? " (replaced by an uploaded file)" : ""}`}
                  </Typography>
                  <Button
                    size="small"
                    variant="outlined"
                    color="inherit"
                    disabled={disabled}
                    onClick={() => edit({ ...form, inputs: Object.fromEntries(defaulted.filter(([each]) => each !== name)) as Form["inputs"] }, true)}
                  >
                    {`Remove ${name}`}
                  </Button>
                </Box>
              ))}
            </Box>
          )}
          <input ref={picker} type="file" multiple hidden aria-label="Add files" onChange={(event) => { upload(event.target.files ?? []); event.target.value = ""; }} />
          <Box sx={{ display: "flex", alignItems: "center", gap: 1.5 }}>
            <Button variant="outlined" color="inherit" disabled={disabled || attach.isPending} onClick={() => picker.current?.click()}>
              Add files
            </Button>
            {fileInputs.length === 0 && declared.isSuccess && <Typography sx={quiet}>This plugin declares no file inputs.</Typography>}
          </Box>
          {attach.isError && <Alert severity="error">{attach.error.message}</Alert>}
        </Box>
      </Part>
      {controls.length > 0 && (
        <Part name="Controls">
          <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
            {controls.map((control) => {
              const value = form.controls[control.name];
              const errors = problem(named(`controls.${control.name}`), control.description);
              if (control.type === "array" || control.type === "object")
                return <JsonControl invalidFields={invalidFields} key={control.name} control={control} value={value} disabled={disabled} error={errors} onCommit={(next) => setControl(control, next)} />;
              if (control.type === "boolean")
                return (
                  <FormControlLabel
                    key={control.name}
                    label={control.label}
                    control={<Checkbox checked={value === true} disabled={disabled || control.fixed} onChange={(event) => setControl(control, event.target.checked)} />}
                  />
                );
              if (control.choices)
                return (
                  <TextField
                    key={control.name}
                    select
                    size="small"
                    label={control.label}
                    value={value === undefined ? "" : String(value)}
                    disabled={disabled || control.fixed}
                    {...errors}
                    slotProps={{ select: { native: true } }}
                    onChange={(event) => setControl(control, control.choices?.find((each) => String(each) === event.target.value))}
                    sx={{ maxWidth: 320 }}
                  >
                    <option value="" />
                    {control.choices.map((each) => (
                      <option key={String(each)} value={String(each)}>{String(each)}</option>
                    ))}
                  </TextField>
                );
              const numeric = control.type === "number" || control.type === "integer";
              return (
                <TextField
                  key={control.name}
                  size="small"
                  type={numeric ? "number" : "text"}
                  label={control.label}
                  value={value === undefined || value === null ? "" : String(value)}
                  disabled={disabled || control.fixed}
                  {...errors}
                  slotProps={{ htmlInput: numeric ? { min: control.min, max: control.max, step: control.type === "integer" ? 1 : "any" } : {} }}
                  onChange={(event) => edit({ ...form, controls: nextControls(form.controls, control.name, event.target.value, numeric) })}
                  onBlur={saveForm}
                  sx={{ maxWidth: 320 }}
                />
              );
            })}
          </Box>
        </Part>
      )}
      <TextField
        label="Reference iteration"
        size="small"
        value={form.reference ?? ""}
        disabled={disabled}
        {...problem(named("reference"), "Optional. An earlier iteration that illustrates the intended effect.")}
        onChange={(event) => edit({ ...form, reference: event.target.value === "" ? null : event.target.value })}
        onBlur={saveForm}
        sx={{ maxWidth: 360 }}
      />
      {exploring && (
        <Part name="Objective">
          <Box sx={{ display: "flex", alignItems: "flex-start", gap: 1.5, flexWrap: "wrap" }}>
            <TextField
              select
              size="small"
              label="Summary"
              value={String(objective?.summary_id ?? "")}
              disabled={disabled}
              {...problem(named("objective", "objective.summary_id"), summaryIds.length === 0 ? "Add a summary to name an objective." : "Optional.")}
              slotProps={{ select: { native: true } }}
              onChange={(event) =>
                edit({ ...form, objective: event.target.value === "" ? null : { summary_id: event.target.value, sense: objective?.sense ?? "maximize" } }, true)
              }
              sx={{ minWidth: 240 }}
            >
              <option value="" />
              {summaryIds.map((id) => (
                <option key={id} value={id}>{id}</option>
              ))}
            </TextField>
            <TextField
              select
              size="small"
              label="Direction"
              value={String(objective?.sense ?? "maximize")}
              disabled={disabled || objective === null}
              {...problem(named("objective.sense"))}
              slotProps={{ select: { native: true } }}
              onChange={(event) => edit({ ...form, objective: { ...objective, sense: event.target.value } }, true)}
            >
              <option value="maximize">maximize</option>
              <option value="minimize">minimize</option>
            </TextField>
          </Box>
        </Part>
      )}
      <Part name="Questions">
        <RubricEditor
          rowKinds={declared.data?.row_kinds ?? []}
          questions={form.questions}
          summaries={form.summaries}
          disabled={disabled}
          errors={refusals}
          onChange={(questions, summaries) => edit({ ...form, questions, summaries }, true)}
        />
      </Part>
      {exploring && (
        <Part name="Target conditions">
          <ConditionsEditor
            conditions={form.conditions}
            summaries={form.summaries}
            disabled={disabled}
            errors={refusals}
            onChange={(conditions) => edit({ ...form, conditions }, true)}
          />
        </Part>
      )}
      {declared.isError && <Alert severity="error">{declared.error.message}</Alert>}
      {save.isError && <Alert severity="error">{save.error.message}</Alert>}
    </Box>
  );
}
