import { Alert, Box, Button, TextField, Typography } from "@mui/material";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useApi } from "./api/ApiContext";
import { Part } from "./Part";
import { branchesKey, cardsKey, ensureOk, unwrap, type OpenCard } from "./queries";
import { quiet } from "./theme";

type Row = { question_id: string | null; kind_id: string; text: string; value: number | string | null; every_image: boolean };
type Form = { change: string; context: string; sample_count: number | null; rows: Row[] };

/** What Optimus's `clo schema row-kinds` says of one kind; the form reads labels, bounds, units and allowed values from here only. */
type RowKind = {
  kind_id: string;
  label: string;
  answer_type: string;
  bounds?: { min?: number; max?: number };
  units?: string;
  allowed_values?: (number | string)[];
};

function useRowKinds(): RowKind[] {
  const api = useApi();
  const kinds = useQuery({
    queryKey: ["row-kinds"] as const,
    queryFn: async () => unwrap(await api.GET("/api/project/row-kinds"), "The studio did not read the row kinds.") as { row_kinds?: RowKind[] },
  });
  return kinds.data?.row_kinds ?? [];
}

const formOf = (card: OpenCard): Form => ({
  change: card.change,
  context: card.context,
  sample_count: card.sample_count,
  rows: card.rows.map(({ question_id, kind_id, text, value, every_image }) => ({ question_id, kind_id, text, value, every_image })),
});

/** The change card as a form the operator edits; each save sends the whole form, and while a reply runs nothing can be edited. */
export function ChangeDraft({ branch, card, locked }: { branch: string; card: OpenCard; locked: boolean }) {
  const api = useApi();
  const queries = useQueryClient();
  const kinds = useRowKinds();
  const [form, setForm] = useState<Form>(() => formOf(card));
  const stored = JSON.stringify(formOf(card));
  const [sent, setSent] = useState(stored);
  // When what the studio holds changes, the form shows it (React's adjust-state-during-render pattern).
  const [seen, setSeen] = useState(stored);
  if (seen !== stored) {
    setSeen(stored);
    setSent(stored);
    setForm(JSON.parse(stored) as Form);
  }
  const disabled = locked || card.replying;

  const save = useMutation({
    mutationFn: async (next: Form) => {
      setSent(JSON.stringify(next));
      return ensureOk(
        await api.PUT("/api/project/branches/{branch}/card", { params: { path: { branch } }, body: { ...next, files: card.files } }),
        "The studio did not save the draft.",
      );
    },
    onSettled: () => Promise.all([queries.invalidateQueries({ queryKey: cardsKey(branch) }), queries.invalidateQueries({ queryKey: branchesKey })]),
  });

  /** Edit the form in the browser; `now` also saves it, for controls that finish with one action. */
  const edit = (next: Form, now = false) => {
    setForm(next);
    if (now) save.mutate(next);
  };
  /** A field saves when it loses focus, but only if the form differs from the one last sent or read. */
  const saveForm = () => {
    if (JSON.stringify(form) !== sent) save.mutate(form);
  };
  const setRow = (index: number, row: Row, now = false) => edit({ ...form, rows: form.rows.map((existing, at) => (at === index ? row : existing)) }, now);
  const kindOf = (id: string) => kinds.find((kind) => kind.kind_id === id);

  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
      <TextField
        label="What to change"
        multiline
        size="small"
        value={form.change}
        disabled={disabled}
        onChange={(event) => edit({ ...form, change: event.target.value })}
        onBlur={saveForm}
      />
      <TextField
        label="Context"
        multiline
        size="small"
        value={form.context}
        disabled={disabled}
        onChange={(event) => edit({ ...form, context: event.target.value })}
        onBlur={saveForm}
      />
      <TextField
        label="Image count"
        type="number"
        size="small"
        value={form.sample_count ?? ""}
        disabled={disabled}
        slotProps={{ htmlInput: { min: 1 } }}
        onChange={(event) => edit({ ...form, sample_count: event.target.value === "" ? null : Number(event.target.value) })}
        onBlur={saveForm}
        sx={{ maxWidth: 160 }}
      />
      <Part name="How to judge it">
        <Box component="ul" aria-label="How to judge it" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: 1 }}>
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
                  onChange={(event) => setRow(index, { ...row, kind_id: event.target.value, value: null }, true)}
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
                  onChange={(event) => setRow(index, { ...row, text: event.target.value })}
                  onBlur={saveForm}
                  sx={{ flex: 1, minWidth: 240 }}
                />
                <RowValue row={row} kind={kind} disabled={disabled} onChange={(value, now) => setRow(index, { ...row, value }, now)} onBlur={saveForm} />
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
        </Box>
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
