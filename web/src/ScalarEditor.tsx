import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Alert, Box, Button, MenuItem, TextField, Typography } from "@mui/material";
import { type Schema, getScalars } from "./studio";
import { parseExact } from "./numbers";
import { Section, asList, asRecord, str } from "./EditFields";
import { mono, quiet } from "./theme";

type Field = Schema["ScalarField"];

/** A value as text, keeping a raw large integer's digits. */
const show = (value: unknown): string => (JSON.isRawJSON(value) ? str(asRecord(value).rawJSON) : String(value));

/** The value one field would take from its text: undefined while the text is not a valid replacement. */
export function scalarValue(field: Field, text: string): { value?: unknown; problem?: string } {
  if (field.type === "text")
    return field.choices?.length && !field.choices.includes(text)
      ? { problem: "Choose one of the installed choices." }
      : { value: text };
  if (field.type === "boolean") return { value: text === "true" };
  if (field.type === "integer" ? !/^-?\d+$/.test(text.trim()) : text.trim() === "")
    return { problem: field.type === "integer" ? "A whole number." : "A number." };
  let value: unknown;
  try {
    value = parseExact(text.trim(), { largeIntegers: "raw" });
  } catch {
    return { problem: "A number." };
  }
  const numeric = (input: unknown) => (JSON.isRawJSON(input) ? BigInt(show(input)) : Number(input));
  const exact = numeric(value);
  if (typeof exact === "number" && (typeof value !== "number" || !Number.isFinite(exact)))
    return { problem: "A number." };
  const below = field.min != null && exact < numeric(field.min);
  const above = field.max != null && exact > numeric(field.max);
  if (below || above) return { problem: `From ${show(field.min ?? "any")} to ${show(field.max ?? "any")}.` };
  return { value };
}

/** True when a replacement says nothing the workflow does not already say; 7.0 and 7 are one number. */
const unchanged = (field: Field, value: unknown): boolean =>
  field.type === "text" || field.type === "boolean" ? value === field.value : show(value) === show(field.value);

/** Structural edits, tests and repeated paths depend on order. Leave those to the patch editor. */
function simpleReplacements(edits: unknown[], fields: Field[]) {
  const available = new Set(fields.map((field) => field.path));
  return edits.every((edit) => {
    const op = asRecord(edit);
    return op.op === "replace" && "value" in op && available.delete(str(op.path));
  });
}

function Row({
  field,
  edits,
  disabled,
  onChange,
  onInvalid,
}: {
  onInvalid: (invalid: boolean) => void;
  field: Field;
  edits: unknown[];
  disabled: boolean;
  onChange: (edits: unknown[]) => void;
}) {
  const held = edits.map(asRecord).find((op) => op.path === field.path);
  const heldText = held ? show(held.value) : show(field.value);
  const [text, setText] = useState(heldText);
  const sent = useRef(heldText);
  // Text the patch changed elsewhere replaces what is typed; text this row just sent is left alone.
  useEffect(() => {
    if (heldText === sent.current) return;
    sent.current = heldText;
    setText(heldText);
  }, [heldText]);
  const { problem } = scalarValue(field, text);
  const proposal = held && !unchanged(field, held.value) ? held : null;
  const choices = field.type === "boolean" ? ["true", "false"] : field.choices;
  const commit = (next: string) => {
    setText(next);
    const result = scalarValue(field, next);
    onInvalid(result.value === undefined);
    if (result.value === undefined) return;
    sent.current = show(result.value);
    const rest = edits.filter((op) => asRecord(op).path !== field.path);
    onChange(
      unchanged(field, result.value) ? rest : [...rest, { op: "replace", path: field.path, value: result.value }],
    );
  };
  return (
    <Box
      sx={{ display: "flex", gap: 1, alignItems: "flex-start", flexWrap: "wrap" }}
      role="group"
      aria-label={`${field.node} ${field.field}`}
    >
      <Box sx={{ flex: 1, minWidth: 200 }}>
        <Typography sx={{ fontWeight: 600 }}>{`${field.class_type} · ${field.field}`}</Typography>
        <Typography sx={{ ...quiet, ...mono }}>{`node ${field.node} · ${field.path}`}</Typography>
        <Typography sx={quiet}>
          {proposal ? `Proposed ${show(proposal.value)} (now ${show(field.value)})` : `Now ${show(field.value)}`}
        </Typography>
      </Box>
      <TextField
        select={choices !== undefined && choices.length > 0}
        size="small"
        label={`New ${field.field}`}
        value={text}
        disabled={disabled}
        error={problem !== undefined}
        helperText={
          problem ??
          (field.min != null || field.max != null
            ? `From ${show(field.min ?? "any")} to ${show(field.max ?? "any")}.`
            : undefined)
        }
        onChange={(event) => commit(event.target.value)}
        sx={{ width: 220 }}
        slotProps={{ htmlInput: { style: { ...mono } } }}
      >
        {(choices ?? []).map((choice) => (
          <MenuItem key={choice} value={choice}>
            {choice}
          </MenuItem>
        ))}
      </TextField>
      {(proposal || problem) && (
        <Button
          size="small"
          color="inherit"
          disabled={disabled}
          onClick={() => commit(show(field.value))}
          sx={{ alignSelf: "center" }}
        >
          Revert
        </Button>
      )}
    </Box>
  );
}

/** Exact scalar edits of the parent workflow. The installed fields are read when the panel opens; each replacement is an ordinary patch operation. */
export function ScalarEditor({
  project,
  change,
  edits,
  disabled,
  onChange,
  invalid,
  onInvalid,
}: {
  invalid: string | null;
  onInvalid: (path: string | null) => void;
  project: string | undefined;
  change: string | null;
  edits: unknown;
  disabled: boolean;
  onChange: (edits: unknown[]) => void;
}) {
  const [opened, setOpened] = useState(false);
  const [filter, setFilter] = useState("");
  const scalars = useQuery({
    queryKey: ["scalars", project ?? null, change],
    queryFn: ({ signal }) => getScalars(project ?? "", change ?? "", signal),
    enabled: opened && project !== undefined && change !== null,
    retry: false,
    retryOnMount: false,
    networkMode: "always",
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
  const list = asList(edits);
  const simple = simpleReplacements(list, scalars.data?.fields ?? []);
  const needle = filter.trim().toLowerCase();
  const fields = (scalars.data?.fields ?? []).filter(
    (field) => !needle || `${field.class_type} ${field.field} ${field.node}`.toLowerCase().includes(needle),
  );
  return (
    <Section
      field="scalar"
      title="Exact values"
      note="Replace a setting the parent workflow already has. Each replacement becomes an operation in the patch below; no language model is involved."
    >
      {change === null ? (
        <Typography sx={quiet}>Exact values need a parent workflow.</Typography>
      ) : (
        <Box
          component="details"
          onToggle={(event: React.SyntheticEvent<HTMLDetailsElement>) => setOpened(event.currentTarget.open)}
        >
          <Box component="summary" sx={{ cursor: "pointer", ...quiet }}>
            Edit installed fields
          </Box>
          {scalars.isError ? (
            <Box sx={{ display: "flex", gap: 1, alignItems: "center" }}>
              <Typography
                color="error"
                variant="caption"
              >{`The installed fields are not available. ${scalars.error.message}`}</Typography>
              <Button size="small" color="inherit" disabled={scalars.isFetching} onClick={() => void scalars.refetch()}>
                Retry
              </Button>
            </Box>
          ) : scalars.data === undefined ? (
            <Typography sx={quiet}>Loading…</Typography>
          ) : !simple ? (
            <Alert severity="info">Use JSON Patch below to preserve the order of these expert edits.</Alert>
          ) : (
            <Box sx={{ display: "flex", flexDirection: "column", gap: 1.25, mt: 1 }}>
              {scalars.data.warning && <Alert severity="warning">{scalars.data.warning}</Alert>}
              <TextField
                size="small"
                disabled={!!invalid}
                label="Find a field"
                value={filter}
                onChange={(event) => setFilter(event.target.value)}
              />
              {fields.length === 0 && <Typography sx={quiet}>No matching fields.</Typography>}
              {fields.map((field) => (
                <Row
                  key={field.path}
                  field={field}
                  edits={list}
                  disabled={disabled || (!!invalid && invalid !== field.path)}
                  onInvalid={(bad) => onInvalid(bad ? field.path : null)}
                  onChange={onChange}
                />
              ))}
            </Box>
          )}
        </Box>
      )}
    </Section>
  );
}
