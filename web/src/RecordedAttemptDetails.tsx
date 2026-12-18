import { useState } from "react";
import { Box, Button, Typography } from "@mui/material";
import { sectionLabel } from "./browseStyles";
import type { AttemptView } from "./attempts";

type Result = NonNullable<AttemptView["result"]>;
type Slot = Result["slots"][number];

const line = { fontSize: 12.5, color: "text.secondary", whiteSpace: "pre-wrap", overflowWrap: "anywhere" } as const;

function unreadableWords(kinds: string[] | undefined): string[] {
  return (kinds ?? []).map((kind) => `The record's ${kind} could not be read.`);
}

/** One piece of evidence an output lacked. An entry about the whole output states no target. */
export function missingEvidenceLine(missing: { kind: string; target?: string | null }): string {
  return `Missing evidence ${missing.kind}${missing.target == null ? "" : `: ${missing.target}`}`;
}

/** What the engine recorded for one output, as plain lines: its own checks, detections, metrics and missing evidence. */
function slotLines(slot: Slot): string[] {
  return [
    ...(slot.checks ?? []).map((check) => `Check ${check.name}: ${check.status}${check.reason == null ? "" : ` (${check.reason})`}`),
    ...Object.entries(slot.recorded_detections ?? {}).map(([element, verdict]) => `Detection ${element}: ${verdict}`),
    ...Object.entries(slot.metrics ?? {}).map(([metric, value]) => `Metric ${metric}: ${value}`),
    ...(slot.missing_evidence ?? []).map(missingEvidenceLine),
    ...unreadableWords(slot.unreadable_evidence),
  ];
}

function runLines(result: Result | null): string[] {
  if (result === null) return [];
  return [
    ...Object.entries(result.checks ?? {}).map(
      ([name, summary]) => `Check ${name}: ${summary.status} (${summary.passed} passed, ${summary.failed} failed, ${summary.unverified} unverified)`,
    ),
    ...unreadableWords(result.unreadable_evidence),
  ];
}

type Prose = NonNullable<Extract<AttemptView["error_details"], { state: "recorded" }>["prose"]>;
type ProseValue = Prose[string];

/** A stated value laid out as it nests: each key beside its own value, every value as ordinary text. */
function ProseTree({ value }: { value: ProseValue }) {
  if (value !== null && typeof value === "object") {
    const entries: [string, ProseValue][] = Array.isArray(value) ? value.map((item, position) => [String(position), item]) : Object.entries(value);
    return (
      <Box component="ul" sx={{ m: 0, pl: 2, listStyle: "none" }}>
        {entries.map(([key, child]) => (
          <Typography component="li" key={key} sx={line}>
            <Box component="span" sx={{ mr: 0.75, fontWeight: 600 }}>{key}</Box>
            <ProseTree value={child} />
          </Typography>
        ))}
      </Box>
    );
  }
  return <Box component="span">{String(value)}</Box>;
}

function FailureFields({ details }: { details: Extract<AttemptView["error_details"], { state: "recorded" }> }) {
  const fields = [
    ["Phase", details.phase],
    ["Code", details.code],
    ["Message", details.message],
    ["Node", details.node_id],
  ] as const;
  return (
    <Box component="ul" sx={{ m: 0, p: 0, listStyle: "none" }}>
      {fields.map(([name, value]) =>
        value === null ? null : (
          <Typography component="li" key={name} sx={line}>
            <Box component="span" sx={{ mr: 0.75, fontWeight: 600 }}>{name}</Box>
            <Box component="span">{value}</Box>
          </Typography>
        ),
      )}
      {details.prose !== null && (
        <Typography component="li" sx={line}>
          <Box component="span" sx={{ fontWeight: 600 }}>Prose</Box>
          <ProseTree value={details.prose} />
        </Typography>
      )}
    </Box>
  );
}

/**
 * What the engine recorded beside the verdicts: the failure it stated, its nested prose, and each output's checks, detections,
 * metrics and missing evidence. It shows the record as written, opens from one control so the result stays compact, and appears
 * only when the record states something. Verdicts and scores keep their own place and words.
 */
export function RecordedAttemptDetails({ attempt }: { attempt: AttemptView }) {
  const [open, setOpen] = useState(false);
  const failure = attempt.error_details.state === "recorded" ? attempt.error_details : null;
  const stated = failure !== null && [failure.phase, failure.code, failure.message, failure.node_id, failure.prose].some((value) => value !== null);
  const run = runLines(attempt.result);
  const outputs = (attempt.result?.slots ?? []).map((slot) => ({ slot, lines: slotLines(slot) })).filter(({ lines }) => lines.length > 0);
  if (!stated && run.length === 0 && outputs.length === 0) return null;
  return (
    <Box component="section" aria-label="Recorded details" sx={{ mb: 2, maxWidth: 560 }}>
      <Button size="small" aria-expanded={open} aria-controls="attempt-recorded-details" onClick={() => setOpen(!open)}>
        Recorded details
      </Button>
      {open && (
        <Box id="attempt-recorded-details" sx={{ mt: 1 }}>
          {stated && failure !== null && (
            <Box component="section" aria-label="Recorded failure" sx={{ mb: 1 }}>
              <Typography sx={{ ...sectionLabel, pb: "4px" }}>Failure</Typography>
              <FailureFields details={failure} />
            </Box>
          )}
          {run.length > 0 && (
            <Box component="ul" aria-label="Recorded checks" sx={{ m: 0, mb: 1, p: 0, listStyle: "none" }}>
              {run.map((text) => (
                <Typography component="li" key={text} sx={line}>
                  {text}
                </Typography>
              ))}
            </Box>
          )}
          {outputs.map(({ slot, lines }) => (
            <Box component="section" aria-label={`Recorded evidence · Output ${slot.index}`} key={slot.slot_id} sx={{ mb: 1 }}>
              <Typography sx={{ ...sectionLabel, pb: "4px" }}>{`Output ${slot.index}`}</Typography>
              <Box component="ul" sx={{ m: 0, p: 0, listStyle: "none" }}>
                {lines.map((text, position) => (
                  <Typography component="li" key={position} sx={line}>
                    {text}
                  </Typography>
                ))}
              </Box>
            </Box>
          ))}
        </Box>
      )}
    </Box>
  );
}
