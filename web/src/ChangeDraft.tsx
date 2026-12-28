import { Alert, Box, Button, TextField, Typography } from "@mui/material";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type DragEvent, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useApi } from "./api/ApiContext";
import { AttachmentThumb } from "./Attachment";
import { Part } from "./Part";
import { branchesKey, cardsKey, type ChangeForm, type DraftEdit, ensureOk, type OpenCard, useAttach, useChangeForm } from "./queries";
import { quiet } from "./theme";

/** The draft as the browser edits it: the image count may be blank while the operator types. */
type Form = Omit<DraftEdit, "sample_count"> & { sample_count: number | null };

/** The fields the operator edits here; the rest of the draft (questions, summaries, controls, reference, inputs) is kept as the studio holds it. */
const EDITABLE = ["change", "context", "sample_count", "files"] as const;

/** What the first save of a new change holds: the form's defaults as Optimus gave them, with no instruction yet. */
export function draftFromForm(form: ChangeForm): DraftEdit {
  const { defaults } = form;
  const list = (value: unknown): Record<string, unknown>[] => (Array.isArray(value) ? (value as Record<string, unknown>[]) : []);
  const record = (value: unknown): Record<string, unknown> => (value !== null && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : {});
  return {
    change: typeof defaults.instruction === "string" ? defaults.instruction : "",
    context: typeof defaults.context === "string" ? defaults.context : "",
    sample_count: typeof defaults.sample_count === "number" ? defaults.sample_count : 1,
    files: [],
    questions: list(defaults.questions),
    summaries: list(defaults.summaries),
    controls: record(defaults.controls),
    reference: typeof defaults.reference === "string" ? defaults.reference : null,
    inputs: record(defaults.inputs),
  } as DraftEdit;
}

const formOf = (card: OpenCard): Form => ({
  change: card.change,
  context: card.context,
  sample_count: card.sample_count,
  files: card.files.map(({ attachment, input }) => ({ attachment, input: input ?? null })),
  questions: card.questions,
  summaries: card.summaries,
  controls: card.controls,
  reference: card.reference ?? null,
  inputs: card.inputs,
});

/** What a save sends, or null while the image count is blank. */
const edited = (form: Form): DraftEdit | null => (form.sample_count === null ? null : ({ ...form, sample_count: form.sample_count } as DraftEdit));

/** What Run calls before it submits: settles the form and answers whether the stored draft is complete and ready to send. */
export type Settle = () => Promise<boolean>;

const pathOf = (value: unknown): string => (typeof value === "string" ? value : JSON.stringify(value));

/** The change card as a form the operator edits; each save sends the whole draft, and while a reply runs nothing can be edited. */
export function ChangeDraft({ branch, card, locked, register }: { branch: string; card: OpenCard; locked: boolean; register?: (settle: Settle | null) => void }) {
  const api = useApi();
  const queries = useQueryClient();
  const declared = useChangeForm(branch);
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

  const latest = useRef({ form });
  useLayoutEffect(() => {
    latest.current = { form };
    register?.(async () => {
      // A save already in flight (a blur's, say) is waited for, not repeated; then anything it did not send is saved.
      await queue.current.catch(() => undefined);
      const current = latest.current.form;
      setAttempted(true);
      if (current.change.trim() === "" || current.sample_count === null || current.files.some((file) => file.input === null)) return false;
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
    if (!disabled && form.sample_count !== null && JSON.stringify(form) !== sent) save.mutate(form);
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
  const missingChange = attempted && form.change.trim() === "" ? ["Say what to change."] : [];
  const missingCount = form.sample_count === null ? ["Enter a whole number of images, at least 1."] : [];
  const replaced = Object.keys(card.inputs).filter((name) => form.files.some((file) => file.input === name));
  const defaulted = Object.entries(card.inputs);

  return (
    <Box onDragOver={(event) => event.preventDefault()} onDrop={drop} sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
      <TextField
        label="What to change"
        multiline
        minRows={2}
        size="small"
        value={form.change}
        disabled={disabled}
        {...problem([...named("change", "instruction"), ...missingChange])}
        onChange={(event) => edit({ ...form, change: event.target.value })}
        onBlur={saveForm}
      />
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
            <Box component="ul" aria-label="Inputs from defaults" sx={{ m: 0, p: 0, listStyle: "none" }}>
              {defaulted.map(([name, value]) => (
                <Typography component="li" key={name} sx={quiet}>
                  {`${name}: ${(Array.isArray(value) ? value : [value]).map(pathOf).join(", ")}${replaced.includes(name) ? " (replaced by an uploaded file)" : ""}`}
                </Typography>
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
      <Typography sx={quiet}>{`${form.questions.length} questions and ${form.summaries.length} summaries come from the defaults.`}</Typography>
      {declared.isError && <Alert severity="error">{declared.error.message}</Alert>}
      {save.isError && <Alert severity="error">{save.error.message}</Alert>}
    </Box>
  );
}
