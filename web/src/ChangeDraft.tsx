import { Alert, Box, Button, TextField, Typography } from "@mui/material";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Checkbox, FormControlLabel } from "@mui/material";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useApi } from "./api/ApiContext";
import { Part } from "./Part";
import { AttachmentThumb } from "./Attachment";
import { branchesKey, cardsKey, ensureOk, unwrap, type FileRef, type OpenCard, type Verdict } from "./queries";
import { quiet } from "./theme";

type Row = { question_id: string | null; kind_id: string; text: string; value: number | string | null; every_image: boolean };
type Form = { change: string; context: string; sample_count: number | null; rows: Row[]; files: FileRef[] };

/** What Optimus's `clo schema row-kinds` says of one kind; the form reads labels, bounds, units and allowed values from here only. */
type RowKind = {
  kind_id: string;
  label: string;
  answer_type: string;
  bounds?: { min?: number; max?: number };
  units?: string;
  allowed_values?: (number | string)[];
};

function useRowKinds(): { kinds: RowKind[]; ready: boolean } {
  const api = useApi();
  const kinds = useQuery({
    queryKey: ["row-kinds"] as const,
    queryFn: async () => unwrap(await api.GET("/api/project/row-kinds"), "The studio did not read the row kinds.") as { row_kinds?: RowKind[] },
  });
  return { kinds: kinds.data?.row_kinds ?? [], ready: !kinds.isPending };
}

/** An input Optimus's plugin declares (`clo schema plugin`); the form offers the names and no others. */
type DeclaredInput = { name: string };

function useDeclaredInputs(): DeclaredInput[] {
  const api = useApi();
  const inputs = useQuery({
    queryKey: ["plugin-inputs"] as const,
    queryFn: async () => unwrap(await api.GET("/api/project/plugin-inputs"), "The studio did not read the plugin's inputs.") as { inputs?: DeclaredInput[] },
  });
  return inputs.data?.inputs ?? [];
}

/** Optimus's verdict on the stored draft; it is re-requested whenever the card's queries are invalidated, which each save does when it settles. */
export function useVerdict(branch: string, enabled = true) {
  const api = useApi();
  return useQuery({ ...verdictQuery(api, branch), enabled });
}

function verdictQuery(api: ReturnType<typeof useApi>, branch: string) {
  return {
    queryKey: [...cardsKey(branch), "validation"] as const,
    queryFn: async () => unwrap(await api.POST("/api/project/branches/{branch}/card/validate", { params: { path: { branch } } }), "The studio did not validate the draft.") as Verdict,
    retry: false,
  };
}

/** What Approve & Go calls before it submits: settles the form and answers whether the stored draft is valid and ready to send. */
export type Settle = () => Promise<boolean>;

const formOf = (card: OpenCard): Form => ({
  change: card.change,
  context: card.context,
  sample_count: card.sample_count,
  rows: card.rows.map(({ question_id, kind_id, text, value, every_image }) => ({ question_id, kind_id, text, value, every_image })),
  files: card.files.map(({ attachment, input }) => ({ attachment, dest: null, input: input ?? null })),
});

/** The change card as a form the operator edits; each save sends the whole form, and while a reply runs nothing can be edited. */
export function ChangeDraft({ branch, card, locked, register }: { branch: string; card: OpenCard; locked: boolean; register?: (settle: Settle | null) => void }) {
  const api = useApi();
  const queries = useQueryClient();
  const { kinds, ready } = useRowKinds();
  const declared = useDeclaredInputs();
  const [form, setForm] = useState<Form>(() => formOf(card));
  const stored = JSON.stringify(formOf(card));
  const [sent, setSentState] = useState(stored);
  /** The same value, readable at once by Approve & Go, which must not wait for a render to see a save fail. */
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
    const keep = <K extends keyof Form>(key: K) =>
      JSON.stringify(form[key]) !== JSON.stringify(before[key]) && JSON.stringify(form[key]) !== JSON.stringify(next[key]);
    const kept = { change: keep("change"), context: keep("context"), sample_count: keep("sample_count"), rows: keep("rows"), files: keep("files") };
    setSeen(stored);
    setSentState(stored);
    setForm({
      change: kept.change ? form.change : next.change,
      context: kept.context ? form.context : next.context,
      sample_count: kept.sample_count ? form.sample_count : next.sample_count,
      rows: kept.rows ? form.rows : next.rows,
      files: kept.files ? form.files : next.files,
    });
    if (Object.values(kept).some(Boolean)) setPending(true);
  }
  const disabled = locked || card.replying;
  const verdict = useVerdict(branch);

  /** Every save waits for the one before it, so an older save cannot land after a newer one. */
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const save = useMutation({
    mutationFn: (next: Form) => {
      const sending = JSON.stringify(next);
      setSent(sending);
      const run = queue.current
        .catch(() => undefined)
        .then(async () =>
          ensureOk(await api.PUT("/api/project/branches/{branch}/card", { params: { path: { branch } }, body: next }), "The studio did not save the draft."),
        )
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
      try {
        if (JSON.stringify(current) !== sentNow.current) await save.mutateAsync(current);
        await queries.cancelQueries({ queryKey: verdictQuery(api, branch).queryKey });
        const read = await queries.fetchQuery({ ...verdictQuery(api, branch), staleTime: 0 });
        return read.valid && current.files.every((file) => file.input !== null);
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
    setForm(next);
    if (now) save.mutate(next);
  };
  /** A field saves when it loses focus, but only if the form differs from the one last sent or read. */
  const saveForm = () => {
    if (!disabled && JSON.stringify(form) !== sent) save.mutate(form);
  };
  const setRow = (index: number, row: Row, now = false) => edit({ ...form, rows: form.rows.map((existing, at) => (at === index ? row : existing)) }, now);
  const kindOf = (id: string) => kinds.find((kind) => kind.kind_id === id);

  const errors = verdict.data?.errors ?? [];
  const fieldErrors = (field: string, questionId?: string | null) =>
    errors.filter((each) => each.field === field && (field !== "row" || each.question_id === questionId)).map((each) => each.correction);
  /** The props that mark a field invalid and describe why. */
  const problem = (corrections: string[], helper?: string) => {
    const lines = [...corrections, ...(helper ? [helper] : [])];
    return { error: corrections.length > 0, helperText: lines.length > 0 ? lines.join(" ") : undefined };
  };
  const fileError = (attachment: string) => errors.filter((each) => each.field === "files" && each.attachment === attachment).map((each) => each.correction);
  const inWords = (each: Verdict["errors"][number]) => `${each.path} (${each.code}): ${each.correction}`;
  const unplaced = errors.filter((each) => each.field === null || (each.field === "files" && !each.attachment)).map(inWords);
  const validationMessages = [...(verdict.isError ? [verdict.error.message] : []), ...unplaced];
  const refusedFiles = card.refusal?.code === "INVALID_FILE";
  const withSummaries = (rows: Verdict["removed"] | undefined) => (rows ?? []).filter((each) => each.summaries.length > 0);
  const removed = withSummaries(verdict.data?.removed);
  const unchecked = withSummaries(verdict.data?.every_image_removed);
  const nameOf = (attachment: string) => card.files.find((file) => file.attachment === attachment)?.name ?? attachment;
  const assign = (index: number, input: string) =>
    edit({ ...form, files: form.files.map((file, at) => (at === index ? { ...file, input: input === "" ? null : input } : file)) }, true);

  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
      <TextField
        label="What to change"
        multiline
        size="small"
        value={form.change}
        disabled={disabled}
        {...problem(fieldErrors("change"))}
        onChange={(event) => edit({ ...form, change: event.target.value })}
        onBlur={saveForm}
      />
      <TextField
        label="Context"
        multiline
        size="small"
        value={form.context}
        disabled={disabled}
        {...problem(fieldErrors("context"))}
        onChange={(event) => edit({ ...form, context: event.target.value })}
        onBlur={saveForm}
      />
      <TextField
        label="Image count"
        type="number"
        size="small"
        value={form.sample_count ?? ""}
        disabled={disabled}
        {...problem(fieldErrors("sample_count"), verdict.data ? `Optimus will use ${verdict.data.sample_count} images` : undefined)}
        slotProps={{ htmlInput: { min: 1 } }}
        onChange={(event) => edit({ ...form, sample_count: event.target.value === "" ? null : Number(event.target.value) })}
        onBlur={saveForm}
        sx={{ maxWidth: 240 }}
      />
      <Part name="How to judge it">
        {ready && <Box component="ul" aria-label="How to judge it" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: 1 }}>
          {form.rows.map((row, index) => {
            const kind = kindOf(row.kind_id);
            return (
              <Box component="li" key={index} sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap" }}>
                <TextField
                  select
                  label="Row type"
                  size="small"
                  value={row.kind_id}
                  disabled={disabled}
                  onChange={(event) => setRow(index, { ...row, kind_id: event.target.value, value: null, every_image: false }, true)}
                  sx={{ minWidth: 200 }}
                  slotProps={{ select: { native: true } }}
                >
                  {!kind && <option value={row.kind_id}>{row.kind_id}</option>}
                  {kinds.map((each) => (
                    <option key={each.kind_id} value={each.kind_id}>{each.label}</option>
                  ))}
                </TextField>
                <TextField
                  label="Question"
                  size="small"
                  value={row.text}
                  disabled={disabled}
                  {...problem(row.question_id ? fieldErrors("row", row.question_id) : [])}
                  onChange={(event) => setRow(index, { ...row, text: event.target.value })}
                  onBlur={saveForm}
                  sx={{ flex: 1, minWidth: 240 }}
                />
                <RowValue row={row} kind={kind} disabled={disabled} onChange={(value, now) => setRow(index, { ...row, value }, now)} onBlur={saveForm} />
                {kind?.answer_type === "boolean" && (
                  <FormControlLabel
                    label="Must be true for every image"
                    disabled={disabled}
                    control={<Checkbox checked={row.every_image} onChange={(event) => setRow(index, { ...row, every_image: event.target.checked }, true)} />}
                  />
                )}
                <Button
                  variant="outlined"
                  color="inherit"
                  disabled={disabled}
                  onClick={() => edit({ ...form, rows: form.rows.filter((_, at) => at !== index) }, true)}
                >
                  Remove row
                </Button>
              </Box>
            );
          })}
        </Box>}
        <Button
          variant="outlined"
          color="inherit"
          disabled={disabled || kinds.length === 0}
          onClick={() => {
            const [first] = kinds;
            if (first) edit({ ...form, rows: [...form.rows, { question_id: null, kind_id: first.kind_id, text: first.label, value: null, every_image: false }] }, true);
          }}
          sx={{ mt: 1 }}
        >
          Add row
        </Button>
      </Part>
      {form.files.length > 0 && (
        <Part name="Files">
          {refusedFiles && <Typography variant="body2" color="error">Optimus did not accept a supplied file; see its answer.</Typography>}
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
                    {...problem(fileError(file.attachment), file.input === null ? "Not sent until an input is chosen." : undefined)}
                    onChange={(event) => assign(index, event.target.value)}
                    sx={{ minWidth: 240 }}
                    slotProps={{ select: { native: true } }}
                  >
                    <option value="" />
                    {declared.map((each) => (
                      <option key={each.name} value={each.name}>{each.name}</option>
                    ))}
                  </TextField>
                </Box>
              );
            })}
          </Box>
        </Part>
      )}
      {(removed.length > 0 || unchecked.length > 0) && (
        <Alert severity="warning" role="status" aria-label="Removed rows">
          {removed.map((each) => (
            <Typography key={each.question_id} variant="body2">
              Removing &ldquo;{each.text}&rdquo; also removes {each.summaries.join(", ")}.
            </Typography>
          ))}
          {unchecked.map((each) => (
            <Typography key={`every-image-${each.question_id}`} variant="body2">
              Without &ldquo;must be true for every image&rdquo;, &ldquo;{each.text}&rdquo; no longer has {each.summaries.join(", ")}.
            </Typography>
          ))}
        </Alert>
      )}
      {validationMessages.length > 0 && (
        <Alert severity="error" role="alert" aria-label="Validation">
          {validationMessages.map((message, at) => (
            <Typography key={at} variant="body2">{message}</Typography>
          ))}
        </Alert>
      )}
      {save.isError && <Alert severity="error">{save.error.message}</Alert>}
    </Box>
  );
}

/** The value control the kind gives: a bounded number, a choice of allowed values, or none. */
function RowValue({ row, kind, disabled, onChange, onBlur }: {
  row: Row;
  kind: RowKind | undefined;
  disabled: boolean;
  onChange: (value: number | string | null, now: boolean) => void;
  onBlur: () => void;
}) {
  if (!kind) return null;
  if (kind.allowed_values && kind.allowed_values.length > 0) {
    return (
      <TextField
        select
        label="Value"
        size="small"
        value={row.value === null ? "" : String(row.value)}
        disabled={disabled}
        onChange={(event) => onChange(kind.allowed_values?.find((allowed) => String(allowed) === event.target.value) ?? null, true)}
        sx={{ minWidth: 160 }}
        slotProps={{ select: { native: true } }}
      >
        <option value="" />
        {kind.allowed_values.map((allowed) => (
          <option key={String(allowed)} value={String(allowed)}>{String(allowed)}</option>
        ))}
      </TextField>
    );
  }
  if (kind.answer_type !== "float" && kind.answer_type !== "integer") return null;
  return (
    <Box sx={{ display: "flex", alignItems: "center", gap: 0.5 }}>
      <TextField
        label="Value"
        type="number"
        size="small"
        value={row.value ?? ""}
        disabled={disabled}
        slotProps={{ htmlInput: { min: kind.bounds?.min, max: kind.bounds?.max, step: kind.answer_type === "integer" ? 1 : "any" } }}
        onChange={(event) => onChange(event.target.value === "" ? null : Number(event.target.value), false)}
        onBlur={onBlur}
        sx={{ width: 140 }}
      />
      {kind.units && <Typography sx={quiet}>{kind.units}</Typography>}
    </Box>
  );
}
