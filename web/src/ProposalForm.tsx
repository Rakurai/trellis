import { Alert, Box, Button, TextField, Typography } from "@mui/material";
import { useState } from "react";
import type { components } from "./api/schema";
import type { Save, VersionView } from "./proposalQueries";

type Check = components["schemas"]["Check"];
type Reference = components["schemas"]["ReferenceView"];

interface CheckDraft {
  id: string;
  label: string;
  kind: Check["kind"];
  scope: Check["scope"];
  measure: string;
  threshold: "" | "score" | "detection";
  value: string;
  direction: "" | "at_least" | "at_most";
  holdsWhen: "" | "present" | "absent";
  evidence: "" | "axis_score" | "detection";
}

interface Draft {
  bindings: Record<string, string>;
  checks: CheckDraft[];
  seeds: string;
  outputCount: string;
  constraints: string;
}

function checkDraft(check: Check): CheckDraft {
  const { threshold } = check;
  return {
    id: check.id,
    label: check.label,
    kind: check.kind,
    scope: check.scope,
    measure: check.measure ?? "",
    threshold: threshold?.kind ?? "",
    value: threshold?.kind === "score" ? String(threshold.value) : "",
    direction: threshold?.kind === "score" ? threshold.direction : "",
    holdsWhen: threshold?.kind === "detection" ? threshold.holds_when : "",
    evidence: check.evidence ?? "",
  };
}

/** The form starts from the displayed version, or empty before the first save. */
function draftOf(version: VersionView | undefined): Draft {
  const config = version?.run_config;
  return {
    bindings: Object.fromEntries((config?.bindings ?? []).map((binding) => [binding.slot, binding.reference_id])),
    checks: (config?.evaluation.checks ?? []).map(checkDraft),
    seeds: (config?.budget.seeds ?? []).join(", "),
    outputCount: config?.budget.output_count == null ? "" : String(config.budget.output_count),
    constraints: (config?.constraints ?? []).join("\n"),
  };
}

/** A draft threshold that is not fully stated is saved as no threshold, and readiness names the check. */
function thresholdOf(draft: CheckDraft): Check["threshold"] {
  if (draft.threshold === "score" && draft.value.trim() !== "" && draft.direction !== "")
    return { kind: "score", value: Number(draft.value), direction: draft.direction };
  if (draft.threshold === "detection" && draft.holdsWhen !== "") return { kind: "detection", holds_when: draft.holdsWhen };
  return null;
}

function checkOf(draft: CheckDraft): Check {
  return {
    id: draft.id,
    label: draft.label,
    kind: draft.kind,
    scope: draft.scope,
    measure: draft.measure.trim() || null,
    threshold: thresholdOf(draft),
    evidence: draft.evidence || null,
  };
}

const wholeNumber = /^\d+$/;

/** The request the draft states, or the words that say what to correct. */
function requestOf(draft: Draft): Save["request"] | string {
  const seedWords = draft.seeds.split(",").map((word) => word.trim()).filter((word) => word !== "");
  if (!seedWords.every((word) => wholeNumber.test(word) && Number.isSafeInteger(Number(word))))
    return "Seeds must be whole numbers separated by commas.";
  const count = draft.outputCount.trim();
  if (count !== "" && !wholeNumber.test(count)) return "Output count must be a whole number.";
  return {
    bindings: Object.entries(draft.bindings)
      .filter(([, referenceId]) => referenceId !== "")
      .map(([slot, reference_id]) => ({ reference_id, slot })),
    checks: draft.checks.map(checkOf),
    seeds: seedWords.map(Number),
    output_count: count === "" ? null : Number(count),
    constraints: draft.constraints.split("\n").map((line) => line.trim()).filter((line) => line !== ""),
  };
}

function nextCheckId(checks: CheckDraft[]): string {
  const used = new Set(checks.map((check) => check.id));
  let n = 1;
  while (used.has(`check-${n}`)) n += 1;
  return `check-${n}`;
}

const options = (choices: [value: string, label: string][]) =>
  choices.map(([value, label]) => (
    <option key={value} value={value}>
      {label}
    </option>
  ));

function Select({
  label,
  value,
  onChange,
  choices,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  choices: [value: string, label: string][];
}) {
  return (
    <TextField select size="small" label={label} value={value} onChange={(event) => onChange(event.target.value)} slotProps={{ select: { native: true } }}>
      {options(choices)}
    </TextField>
  );
}

function CheckFields({
  number,
  draft,
  onChange,
  onRemove,
}: {
  number: number;
  draft: CheckDraft;
  onChange: (change: Partial<CheckDraft>) => void;
  onRemove: () => void;
}) {
  return (
    <Box
      component="fieldset"
      sx={{ m: 0, p: 1.5, border: 1, borderColor: "divider", borderRadius: 1, display: "flex", flexWrap: "wrap", alignItems: "center", gap: 1.5 }}
    >
      <Typography component="legend" sx={{ fontSize: 12.5, fontWeight: 600, px: 0.5 }}>
        {`Check ${number}`}
      </Typography>
      <TextField size="small" label="Label" value={draft.label} onChange={(event) => onChange({ label: event.target.value })} />
      <Select
        label="Kind"
        value={draft.kind}
        onChange={(kind) => onChange({ kind: kind as Check["kind"] })}
        choices={[
          ["required", "Required"],
          ["optional_target", "Optional target"],
        ]}
      />
      <Select
        label="Scope"
        value={draft.scope}
        onChange={(scope) => onChange({ scope: scope as Check["scope"] })}
        choices={[
          ["per_output", "Each output"],
          ["aggregate", "Set of outputs"],
        ]}
      />
      <TextField size="small" label="Measure" value={draft.measure} onChange={(event) => onChange({ measure: event.target.value })} />
      <Select
        label="Threshold type"
        value={draft.threshold}
        onChange={(threshold) => onChange({ threshold: threshold as CheckDraft["threshold"] })}
        choices={[
          ["", "Not set"],
          ["score", "Score"],
          ["detection", "Detection"],
        ]}
      />
      {draft.threshold === "score" && (
        <>
          <TextField
            size="small"
            type="number"
            label="Threshold value"
            value={draft.value}
            onChange={(event) => onChange({ value: event.target.value })}
          />
          <Select
            label="Direction"
            value={draft.direction}
            onChange={(direction) => onChange({ direction: direction as CheckDraft["direction"] })}
            choices={[
              ["", "Not set"],
              ["at_least", "At least"],
              ["at_most", "At most"],
            ]}
          />
        </>
      )}
      {draft.threshold === "detection" && (
        <Select
          label="Holds when"
          value={draft.holdsWhen}
          onChange={(holdsWhen) => onChange({ holdsWhen: holdsWhen as CheckDraft["holdsWhen"] })}
          choices={[
            ["", "Not set"],
            ["present", "Present"],
            ["absent", "Absent"],
          ]}
        />
      )}
      <Select
        label="Evidence"
        value={draft.evidence}
        onChange={(evidence) => onChange({ evidence: evidence as CheckDraft["evidence"] })}
        choices={[
          ["", "Unverified"],
          ["axis_score", "Per-axis score"],
          ["detection", "Detection"],
        ]}
      />
      <Button size="small" onClick={onRemove}>
        {`Remove check ${number}`}
      </Button>
    </Box>
  );
}

/** Edits the whole proposal state. It is keyed by the displayed version, so a different version resets the draft. */
export function ProposalForm({
  version,
  references,
  pending,
  onSave,
}: {
  version: VersionView | undefined;
  references: Reference[];
  pending: boolean;
  onSave: (save: Save) => void;
}) {
  const [draft, setDraft] = useState(() => draftOf(version));
  const [file, setFile] = useState<File | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const slots = version?.graph?.image_slots ?? [];

  return (
    <Box
      component="form"
      onSubmit={(event) => {
        event.preventDefault();
        const request = requestOf(draft);
        setProblem(typeof request === "string" ? request : null);
        if (typeof request !== "string") onSave({ file, request });
      }}
      sx={{ display: "flex", flexDirection: "column", gap: 2 }}
    >
      <input
        type="file"
        accept=".json,application/json"
        aria-label="Workflow file"
        onChange={(event) => setFile(event.target.files?.[0] ?? null)}
      />
      {slots.map((slot) => (
        <Select
          key={slot}
          label={`Reference for ${slot}`}
          value={draft.bindings[slot] ?? ""}
          onChange={(referenceId) => setDraft({ ...draft, bindings: { ...draft.bindings, [slot]: referenceId } })}
          choices={[
            ["", "No reference"],
            ...references.map((reference): [string, string] => [reference.id, `${reference.purpose} (${reference.filename})`]),
          ]}
        />
      ))}
      {draft.checks.map((check, index) => (
        <CheckFields
          key={check.id}
          number={index + 1}
          draft={check}
          onChange={(change) =>
            setDraft({ ...draft, checks: draft.checks.map((other) => (other.id === check.id ? { ...other, ...change } : other)) })
          }
          onRemove={() => setDraft({ ...draft, checks: draft.checks.filter((other) => other.id !== check.id) })}
        />
      ))}
      <Box>
        <Button
          onClick={() =>
            setDraft({
              ...draft,
              checks: [
                ...draft.checks,
                {
                  id: nextCheckId(draft.checks),
                  label: "",
                  kind: "required",
                  scope: "per_output",
                  measure: "",
                  threshold: "",
                  value: "",
                  direction: "",
                  holdsWhen: "",
                  evidence: "",
                },
              ],
            })
          }
        >
          Add check
        </Button>
      </Box>
      <Box sx={{ display: "flex", flexWrap: "wrap", gap: 1.5 }}>
        <TextField size="small" label="Seeds" value={draft.seeds} onChange={(event) => setDraft({ ...draft, seeds: event.target.value })} />
        <TextField
          size="small"
          type="number"
          label="Output count"
          value={draft.outputCount}
          onChange={(event) => setDraft({ ...draft, outputCount: event.target.value })}
        />
      </Box>
      <TextField
        size="small"
        multiline
        minRows={2}
        label="Constraints"
        helperText="One per line."
        value={draft.constraints}
        onChange={(event) => setDraft({ ...draft, constraints: event.target.value })}
      />
      {problem && <Alert severity="error">{problem}</Alert>}
      <Box>
        <Button type="submit" variant="contained" disabled={pending}>
          Save version
        </Button>
      </Box>
    </Box>
  );
}
