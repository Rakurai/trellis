import { Box, MenuItem, TextField, Typography } from "@mui/material";
import type { Json } from "./studio";
import { type FieldError, Section, asRecord, messagesFor } from "./EditFields";
import { mono, quiet } from "./theme";

const DEFAULT_POLICIES = ["fixed", "increment", "random"];

/** Approved randomness choices: one row per source, with policy and start; frozen values are kept as proposed. */
export function SeedEditor({ captured, pending, controls, proposed, disabled, errors, onChange }: { captured?:boolean; pending?: Set<string>; controls: Json; proposed: Json; disabled: boolean; errors: FieldError[]; onChange: (controls: Json, path?:string) => void }) {
  const rows: Json[] = Array.isArray(controls.randomness) ? (controls.randomness as unknown[]).map(asRecord) : [];
  const frozen: unknown[] = Array.isArray(controls.frozen) ? (controls.frozen as unknown[]) : [];
  const sources: Json[] = Array.isArray(proposed.randomness) ? (proposed.randomness as unknown[]).map(asRecord) : [];
  const set = (next: Json[]) => onChange({ ...controls, randomness: next, frozen });
  const setRow = (index: number, patch: Json) => set(rows.map((row, at) => (at === index ? { ...row, ...patch } : row)));
  const unlisted = sources.filter((source) => !rows.some((row) => row.path === source.path));
  const optionsFor = (path: unknown, current: unknown): string[] => {
    const source = sources.find((each) => each.path === path);
    const given = source && Array.isArray(source.policies) ? (source.policies as unknown[]).map(String) : source && Array.isArray(source.allowed) ? (source.allowed as unknown[]).map(String) : DEFAULT_POLICIES;
    return typeof current === "string" && current !== "" && !given.includes(current) ? [...given, current] : given;
  };
  const errorLines = messagesFor(errors, "controls");
  return (
    <Section title="Randomness" note="How each random source varies across executions. Each approved source takes a policy and a start value.">
      {rows.length === 0 && <Typography sx={quiet}>No randomness sources approved.</Typography>}
      {rows.map((row, index) => (
        <Box key={index} sx={{ display: "flex", gap: 1, alignItems: "flex-start", flexWrap: "wrap" }}>
          <TextField size="small" label="Source path" value={String(row.path ?? "")} disabled={disabled||captured} onChange={(event) => setRow(index, { path: event.target.value })} sx={{ flex: 1, minWidth: 220 }} slotProps={{ htmlInput: { style: { ...mono } } }} />
          <TextField select size="small" label="Policy" value={pending?.has(row.path)?"":String(row.policy ?? "")} disabled={disabled} onChange={(event) => onChange({...controls,randomness:rows.map((r,i)=>i===index?{...r,policy:event.target.value}:r)},row.path)} sx={{ width: 140 }}>
            {optionsFor(row.path, row.policy).map((policy) => (
              <MenuItem key={policy} value={policy}>
                {policy}
              </MenuItem>
            ))}
          </TextField>
          <TextField
            size="small"
            type="number"
            label="Start"
            value={typeof row.start === "number" ? String(row.start) : ""}
            disabled={disabled}
            onChange={(event) => setRow(index, { start: event.target.value === "" ? 0 : Number(event.target.value) })}
            sx={{ width: 140 }}
          />
          <Box component="button" type="button" disabled={disabled||captured} onClick={() => set(rows.filter((_, at) => at !== index))} sx={{ alignSelf: "center", color: "text.secondary", bgcolor: "transparent", border: 1, borderColor: "divider", borderRadius: 1, px: 1, py: 0.5, cursor: "pointer" }}>
            Remove
          </Box>
        </Box>
      ))}
      {unlisted.length > 0 && (
        <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap", alignItems: "center" }}>
          <Typography sx={quiet}>Proposed, not yet approved:</Typography>
          {unlisted.map((source) => (
            <Box
              key={String(source.path)}
              component="button"
              type="button"
              disabled={disabled}
              onClick={() => set([...rows, { path: source.path, policy: optionsFor(source.path, "")[0] ?? "fixed", start: typeof source.start === "number" ? source.start : 0 }])}
              sx={{ ...mono, color: "primary.main", bgcolor: "transparent", border: 1, borderColor: "divider", borderRadius: 1, px: 1, py: 0.5, cursor: "pointer" }}
            >
              {`Approve ${String(source.path)}`}
            </Box>
          ))}
        </Box>
      )}
      <Box component="button" type="button" disabled={disabled||captured} onClick={() => set([...rows, { path: "", policy: "random", start: 0 }])} sx={{ alignSelf: "flex-start", color: "text.primary", bgcolor: "transparent", border: 1, borderColor: "divider", borderRadius: 1, px: 1.5, py: 0.5, cursor: "pointer" }}>
        Add source
      </Box>
      <Typography sx={quiet}>{frozen.length > 0 ? `Frozen values kept as proposed: ${JSON.stringify(frozen)}` : "No frozen values."}</Typography>
      {errorLines.map((message) => (
        <Typography key={message} color="error" variant="caption">
          {message}
        </Typography>
      ))}
    </Section>
  );
}
