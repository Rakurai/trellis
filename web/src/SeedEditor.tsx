import { useState } from "react";
import { Box, Button, MenuItem, TextField, Typography } from "@mui/material";
import type { Json } from "./studio";
import { type FieldError, Section, asList, asRecord, messagesFor, str } from "./EditFields";
import { mono, quiet } from "./theme";

const DEFAULT_POLICIES = ["fixed", "increment", "random"];
const SEED_LIMIT = 18446744073709551615n;

/** Seed text as the operator typed it: digits only, nothing above uint64. Null means refuse the keystroke. */
export function seedText(text: string): string | null {
  if (!/^\d*$/.test(text)) return null;
  if (text === "") return "0";
  const value = BigInt(text);
  return value > SEED_LIMIT ? null : value.toString();
}

const startText = (value: unknown): string =>
  typeof value === "number" || typeof value === "string" ? String(value) : "0";

function requestedValues(row: Json, samples?: number) {
  if (row.policy === "random") return "New value per sample";
  const start = startText(row.start);
  if (!samples || !/^\d+$/.test(start) || !["increment", "fixed"].includes(str(row.policy))) return null;
  const values = Array.from({ length: Math.min(samples, 4) }, (_, i) =>
    row.policy === "fixed" ? start : String(BigInt(start) + BigInt(i)),
  );
  return `Requested · ${values.join(" · ")}${samples > 4 ? " …" : ""}`;
}

/** Approved randomness choices: one row per source, with policy and start; frozen values are kept as proposed. */
export function SeedEditor({
  samples,
  captured,
  pending,
  controls,
  proposed,
  disabled,
  errors,
  onChange,
}: {
  samples?: number;
  captured?: boolean;
  pending?: Set<string>;
  controls: Json;
  proposed: Json;
  disabled: boolean;
  errors: FieldError[];
  onChange: (controls: Json, confirmed?: string) => void;
}) {
  const [refused, setRefused] = useState<number | null>(null);
  const rows: Json[] = asList(controls.randomness).map(asRecord);
  const frozen = asList(controls.frozen);
  const sources: Json[] = asList(proposed.randomness).map(asRecord);
  const set = (next: Json[]) => onChange({ ...controls, randomness: next, frozen });
  const setRow = (index: number, patch: Json) =>
    set(rows.map((row, at) => (at === index ? { ...row, ...patch } : row)));
  const unlisted = sources.filter((source) => !rows.some((row) => row.path === source.path));
  const optionsFor = (path: unknown, current: unknown): string[] => {
    const source = sources.find((each) => each.path === path);
    const given =
      source && Array.isArray(source.policies)
        ? source.policies.map(String)
        : source && Array.isArray(source.allowed)
          ? source.allowed.map(String)
          : DEFAULT_POLICIES;
    return typeof current === "string" && current !== "" && !given.includes(current) ? [...given, current] : given;
  };
  const errorLines = messagesFor(errors, "controls");
  return (
    <Section field="controls" title="Seed controls">
      {rows.map((row, index) => {
        const path = str(row.path);
        const fixed = disabled || frozen.includes(path);
        const node = /^\/([^/]+)\/inputs\/([^/]+)$/.exec(path);
        return (
          <Box
            key={index}
            data-field={"controls.randomness." + index}
            sx={{ display: "flex", gap: 1, alignItems: "flex-start", flexWrap: "wrap" }}
          >
            <Box sx={{ width: "100%", display: "flex", gap: 1.5, flexWrap: "wrap" }}>
              {node && (
                <Typography variant="subtitle2">
                  Node {node[1]} · {node[2]}
                </Typography>
              )}
              {!pending?.has(path) && (
                <Typography sx={{ ...quiet, overflowWrap: "anywhere" }}>{requestedValues(row, samples)}</Typography>
              )}
            </Box>
            <TextField
              size="small"
              label="Source path"
              value={path}
              disabled={fixed || captured}
              onChange={(event) => setRow(index, { path: event.target.value })}
              sx={{ flex: 1, minWidth: 160 }}
              slotProps={{ htmlInput: { style: { ...mono } } }}
            />
            {/* An adapter suggestion is not a decision: the box stays blank until the operator picks, even the proposed value. */}
            <TextField
              select
              size="small"
              label="Policy"
              value={pending?.has(path) ? "" : str(row.policy)}
              disabled={fixed}
              onChange={(event) =>
                onChange(
                  {
                    ...controls,
                    randomness: rows.map((each, at) => (at === index ? { ...each, policy: event.target.value } : each)),
                    frozen,
                  },
                  path,
                )
              }
              sx={{ width: 140 }}
            >
              {optionsFor(row.path, row.policy).map((policy) => (
                <MenuItem key={policy} value={policy}>
                  {policy}
                </MenuItem>
              ))}
            </TextField>
            <TextField
              size="small"
              label="Start"
              value={startText(row.start)}
              disabled={fixed}
              error={refused === index}
              helperText={refused === index ? "A seed is a whole number from 0 to 18446744073709551615." : undefined}
              onChange={(event) => {
                const next = seedText(event.target.value);
                setRefused(next === null ? index : null);
                // Large starts travel as decimal text so no digit is rounded.
                if (next !== null) setRow(index, { start: next });
              }}
              sx={{ width: 190 }}
              slotProps={{ htmlInput: { inputMode: "numeric", style: { ...mono } } }}
            />
            <Button
              size="small"
              variant="outlined"
              color="inherit"
              disabled={fixed || captured}
              onClick={() => set(rows.filter((_, at) => at !== index))}
              sx={{ alignSelf: "center" }}
            >
              Remove
            </Button>
          </Box>
        );
      })}
      {unlisted.length > 0 && (
        <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap", alignItems: "center" }}>
          <Typography sx={quiet}>Proposed, not yet approved:</Typography>
          {unlisted.map((source) => (
            <Button
              key={str(source.path)}
              size="small"
              variant="outlined"
              disabled={disabled}
              onClick={() =>
                set([
                  ...rows,
                  {
                    path: source.path,
                    policy: optionsFor(source.path, "")[0] ?? "fixed",
                    start: startText(source.start),
                  },
                ])
              }
              sx={mono}
            >
              {`Approve ${str(source.path)}`}
            </Button>
          ))}
        </Box>
      )}
      <Button
        size="small"
        variant="outlined"
        color="inherit"
        disabled={disabled || captured}
        onClick={() => set([...rows, { path: "", policy: "random", start: "0" }])}
        sx={{ alignSelf: "flex-start" }}
      >
        Add seed control
      </Button>
      {frozen.length > 0 && <Typography sx={quiet}>Frozen · {JSON.stringify(frozen)}</Typography>}
      {errorLines.map((message) => (
        <Typography key={message} color="error" variant="caption">
          {message}
        </Typography>
      ))}
    </Section>
  );
}
