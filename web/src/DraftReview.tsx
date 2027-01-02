import { fixedRandomness } from "./draws";
import { MediaPreview } from "./MediaView";
import { useState } from "react";
import { Alert, Box, Button, Chip, Typography } from "@mui/material";
import { type FieldError, type Json, type Schema, useFileUrl } from "./studio";
import { Section, asList, asRecord, refPaths, str } from "./EditFields";
import { stable } from "./RunEvidence";
import { mono, quiet } from "./theme";

type Lock = Schema["SampleLock"];

export function inputNames(inputs: Json, short = false) {
  return (
    Object.entries(inputs)
      .map(([key, value]) => {
        const paths = (Array.isArray(value) ? value : [value]).map((each) => {
          const path = str(asRecord(each).path);
          return (short ? path.split("/").at(-1) : path) || "Missing file";
        });
        return `${key}: ${paths.join(", ")}`;
      })
      .join("; ") || "none"
  );
}

const seeds = (controls: Json): string =>
  asList(controls.randomness)
    .map(asRecord)
    .map((row) => `${str(row.path)} ${str(row.policy)} from ${String(row.start)}`)
    .join("; ") || "no randomness sources";

/** The sample a draft was locked from. The lock itself never changes; each half of the draft can return to what it held before. */
export function LockPanel({
  lock,
  inputs,
  overrides,
  controls,
  disabled,
  onRestoreInputs,
  onRestoreRandomness,
}: {
  lock: Lock;
  inputs: Json;
  overrides: Json;
  controls: Schema["Controls"];
  disabled: boolean;
  onRestoreInputs: () => void;
  onRestoreRandomness: () => void;
}) {
  const fileUrl = useFileUrl();
  const inputsChanged = stable({ ...inputs, ...overrides }) !== stable(lock.inputs);
  const controlsChanged = stable(controls) !== stable(lock.controls);
  const state = (changed: boolean) => (
    <Chip
      size="small"
      variant="outlined"
      color={changed ? "warning" : "default"}
      label={changed ? "Changed since lock" : "As locked"}
    />
  );
  return (
    <Section
      title="Locked sample"
      note="The inputs and randomness of one managed sample. Change either before approval; the lock stays recorded."
    >
      <Box sx={{ display: "flex", gap: 2, flexWrap: "wrap" }}>
        <Box component="a" href={fileUrl(lock.path)} target="_blank" rel="noreferrer">
          <MediaPreview path={lock.path} label={`Locked sample ${lock.sample}`}
            style={{ maxWidth: 160, maxHeight: 160, objectFit: "contain", display: "block", borderRadius: 4 }} />
        </Box>
        <Box sx={{ flex: 1, minWidth: 220, display: "flex", flexDirection: "column", gap: 0.75 }}>
          <Typography
            sx={{ ...quiet, ...mono }}
          >{`Sample ${lock.sample} · run ${lock.run} · ${lock.output}`}</Typography>
          <Box sx={{ display: "flex", gap: 1, alignItems: "center", flexWrap: "wrap" }}>
            {state(inputsChanged)}
            <Typography variant="body2">{`Inputs: ${inputNames(lock.inputs)}`}</Typography>
          </Box>
          <Box sx={{ display: "flex", gap: 1, alignItems: "center", flexWrap: "wrap" }}>
            {state(controlsChanged)}
            <Typography variant="body2">{`Randomness: ${seeds(lock.controls)}`}</Typography>
          </Box>
          {asList(lock.controls.frozen).length > 0 && (
            <Typography sx={quiet}>{`Frozen values: ${JSON.stringify(lock.controls.frozen)}`}</Typography>
          )}
        </Box>
      </Box>
      <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap" }}>
        <Button size="small" variant="outlined" color="inherit" disabled={disabled} onClick={onRestoreInputs}>
          Restore earlier inputs
        </Button>
        <Button size="small" variant="outlined" color="inherit" disabled={disabled} onClick={onRestoreRandomness}>
          Restore earlier seeds and samples
        </Button>
      </Box>
      <Typography
        sx={quiet}
      >{`Earlier build inputs: ${inputNames(lock.prior_inputs)}. Earlier render overrides: ${inputNames(lock.prior_overrides)}. Earlier randomness: ${seeds(lock.prior_controls)}, ${lock.prior_count} sample${lock.prior_count === 1 ? "" : "s"}.`}</Typography>
      {fixedRandomness(controls) && (
        <Typography sx={quiet}>To request more samples, set a seed to random or increment.</Typography>
      )}
    </Section>
  );
}

/** Only a declared loader consumes a file, using the first path in a list. An instruction can change loaders. */
export function renderSources(names: string[], build: Json, overrides: Json, instruction: boolean) {
  const paths = new Set([...Object.values(build), ...Object.values(overrides)].flatMap(refPaths));
  const filename = (path: string) => path.split("/").at(-1) || path;
  const labels = new Set<string>();
  const ambiguous = new Set<string>();
  for (const path of paths) {
    const label = filename(path);
    if (labels.has(label)) ambiguous.add(label);
    labels.add(label);
  }
  const first = (value: unknown) => {
    const path = refPaths(value)[0];
    if (!path?.trim()) return "";
    return ambiguous.has(filename(path)) ? path : filename(path);
  };
  const sources = names.map((key) => {
    const original = first(build[key]);
    const replacement = first(overrides[key]);
    if (replacement) {
      return `Render overrides · ${key}: ${replacement}${original ? " replaces " + original : ""}`;
    }
    return `Render input · ${key}: ${original || "to be determined"}`;
  });
  if (!sources.length) return instruction ? "Render inputs · To be determined" : "No render inputs declared";
  return (instruction ? "Basis loaders (may change) · " : "") + sources.join(" · ");
}

export type Summary = {
  branch: string;
  captured: Json;
  outputs: string;
  render: string;
  locked: string;
  inputs: Json;
  overrides: Json;
  controls: Json;
  basis: React.ReactNode;
  source: string;
  changes: string;
  samples: string;
  scoring: string;
  consequence: string;
  invalid: FieldError[];
  warnings: string[];
};

/** Focus the most specific visible editor for a dotted service objection. */
function jump(button: HTMLElement, field: string) {
  const form = button.closest("form");
  if (!form) return;
  const matches = Array.from(form.querySelectorAll<HTMLElement>("[data-field]")).filter((element) => {
    const name = element.dataset.field;
    return name && (name === field || field.startsWith(name + "."));
  });
  const target = matches.sort((a, b) => (b.dataset.field?.length ?? 0) - (a.dataset.field?.length ?? 0))[0];
  if (!target) return;
  for (const panel of form.querySelectorAll("details")) {
    if (panel.contains(button)) panel.open = false;
    else if (panel.contains(target)) panel.open = true;
  }
  const control =
    target.querySelector<HTMLElement>('[aria-invalid="true"]:not(:disabled)') ??
    target.querySelector<HTMLElement>(
      "textarea:enabled,input:enabled:not([type=hidden]),[role=combobox],button:enabled",
    );
  if (control) {
    for (const panel of target.querySelectorAll("details")) {
      if (panel.contains(control)) panel.open = true;
    }
    control.focus();
  }
  (control ?? target).scrollIntoView?.({ block: "center" });
}

/** What approval will do, in one place that stays within reach beside the approval button. */
export function ApprovalReview({
  summary,
  canApprove,
  children,
}: {
  summary: Summary;
  canApprove: boolean;
  children: React.ReactNode;
}) {
  const rows: [string, React.ReactNode][] = [
    ["Branch", summary.branch],
    ["Basis", summary.basis],
    ["Source", summary.source],
    ["Changes", summary.changes],
    ["Sample lock", summary.locked],
    ["Captured defaults", Object.keys(summary.captured).length ? inputNames(summary.captured) : ""],
    ["Build inputs", Object.keys(summary.inputs).length ? inputNames(summary.inputs) : ""],
    ["Render overrides", Object.keys(summary.overrides).length ? inputNames(summary.overrides) : ""],
    ["Render sources", summary.render],
    ["Frozen", asList(summary.controls.frozen).join(", ")],
    ["Seeds", asList(summary.controls.randomness).length ? seeds(summary.controls) : ""],
    ["Samples", summary.samples],
    ["Expected outputs per sample", summary.outputs],
    ["Scoring", summary.scoring],
  ];
  const [open, setOpen] = useState(false);
  return (
    <Box
      component="details"
      aria-label="Review before approval"
      onToggle={(event: React.SyntheticEvent<HTMLDetailsElement>) => setOpen(event.currentTarget.open)}
      sx={{ flex: open ? "1 0 100%" : 1, minWidth: 130, maxHeight: "40vh", overflow: "auto" }}
    >
      <Box component="summary" sx={{ cursor: "pointer" }}>
        Review details
        {!open && summary.invalid[0] && (
          <Typography component="span" variant="body2" color="error">
            {" "}
            · {summary.invalid[0].message}
          </Typography>
        )}
        {summary.warnings.length > 0 &&
          ` · ${summary.warnings.length} warning${summary.warnings.length === 1 ? "" : "s"}`}
      </Box>
      {open && (
        <Box sx={{ display: "flex", flexDirection: "column", gap: 0.5, mt: 0.5 }}>
          {summary.invalid.map(({ field, message }) => (
            <Alert
              key={field + message}
              severity="error"
              sx={{ py: 0 }}
              action={
                /^(source|inputs|summary|context|references|controls|execution|scalar|rubric)(\.|$)/.test(field) && (
                  <Button size="small" onClick={(event) => jump(event.currentTarget, field)}>
                    Go to field
                  </Button>
                )
              }
            >
              {message}
            </Alert>
          ))}
          {summary.warnings.map((message) => (
            <Alert key={message} severity="warning" sx={{ py: 0 }}>
              {message}
            </Alert>
          ))}
          <Typography>
            {canApprove ? "Ready" : "Not ready"} · {summary.consequence}
          </Typography>
          {rows
            .filter(([, value]) => value)
            .map(([label, value]) => (
              <Typography key={label} variant="body2" sx={{ overflowWrap: "anywhere" }}>
                <strong>{label}</strong> {value}
              </Typography>
            ))}
          {children}
        </Box>
      )}
    </Box>
  );
}
