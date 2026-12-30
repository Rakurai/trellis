import { Alert, Box, Typography } from "@mui/material";
import type { Change, Schema } from "./studio";
import { asRecord, str } from "./EditFields";
import { conditionLabel, list, metricLabel, shown } from "./metrics";
import { mono, quiet } from "./theme";

function Evidence({ evidence: e, rubric }: { evidence: Schema["Evidence"]; rubric?: Schema["Rubric"] }) {
  const metric = e.summary?.id ?? e.summary_id;
  const label = (metric && metricLabel(rubric, metric)) || e.question?.text || e.question?.id || "File citation";
  return (
    <Typography sx={{ ...quiet, ...mono, overflowWrap: "anywhere" }}>
      {label}
      {(e.question || metric) &&
        ` · ${e.value == null ? "unavailable" : shown(e.value)} · ${e.available}/${e.total} answers · ${e.missing} missing`}
      {e.files?.length ? ` · ${e.files.join(", ")}` : ""}
      {e.reference && ` · reference ${e.reference}`}
      {e.baseline_value != null && ` · baseline ${shown(e.baseline_value)}`}
      {e.answer_ids?.length ? ` · Selected answers · ${e.answer_ids.join(", ")}` : ""}
      {e.comparison != null && ` · ${shown(e.comparison)}`}
    </Typography>
  );
}

/** One reading of a try or search: the verdict with its lesson, reasons, named objective, conditions and evidence. */
function Interpretation({ a, title, rubric }: { a: Schema["Assessment"]; title: string; rubric?: Schema["Rubric"] }) {
  return (
    <Box component="section" aria-label={`${title} ${a.at}`} sx={{ pl: 1, borderLeft: 2, borderColor: "divider" }}>
      <Typography variant="subtitle2">{`${title} · ${a.at} · ${a.verdict ?? "no verdict"}`}</Typography>
      {a.lesson && <Typography sx={quiet}>{`Lesson: ${a.lesson}`}</Typography>}
      {a.reason && <Typography sx={quiet}>{`Reason: ${a.reason}`}</Typography>}
      {a.rationale && <Typography sx={quiet}>{a.rationale}</Typography>}
      {a.objective && (
        <Typography
          sx={quiet}
        >{`Objective: ${a.objective.sense} ${metricLabel(rubric, a.objective.summary_id)} · ${shown(a.objective.value)} · baseline ${shown(a.objective.baseline_value)}`}</Typography>
      )}
      {a.conditions?.map((each, index) => (
        <Box key={index}>
          <Typography sx={quiet}>{`Condition ${each.condition + 1} · ${each.result} — ${each.rationale}`}</Typography>
          {each.evidence && <Evidence evidence={each.evidence} rubric={rubric} />}
        </Box>
      ))}
      {a.evidence?.map((each, index) => (
        <Evidence key={index} evidence={each} rubric={rubric} />
      ))}
    </Box>
  );
}

/** What an attempt can truthfully be said to be doing, from its own record, the report's end and the live activity. */
export function statusOf(each: Schema["Try"], record: Schema["Report"], live?: Schema["OptimusActivity"]): string {
  if (each.outcome) return each.outcome;
  if (each.ended_at || record.ended_at) return "Ended without an outcome";
  if (live?.try_number == null) return "Status unknown";
  return live.try_number === each.number ? "Underway" : "Unfinished";
}

export function Report({ record, live }: { record: Schema["Report"]; live?: Schema["OptimusActivity"] }) {
  const mandate = asRecord(record.mandate);
  const rubric = record.mandate.rubric;
  const conditions = list(mandate.conditions);
  const pending = live?.active;
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 1.25, pt: 1 }}>
      <details>
        <summary>Accepted mandate and recorded evidence</summary>
        <Box component="pre" sx={{ ...mono, whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
          {JSON.stringify(record, null, 2)}
        </Box>
      </details>
      {record.phase === "interrupted" && (
        <Alert severity="warning">Exploration interrupted. Partial results are retained.</Alert>
      )}
      {record.stop_reason && (
        <Typography>
          {`Ended: ${str(record.stop_reason)}`}
          {record.explanation ? ` — ${str(record.explanation)}` : ""}
        </Typography>
      )}
      {record.interruptions?.map((item, index) => (
        <Typography key={index} color="warning.main">
          Interrupted · {shown(item)}
        </Typography>
      ))}
      {!!pending?.length && <Typography sx={quiet}>{`Pending work: ${pending.join(", ")}`}</Typography>}
      {!pending && !record.ended_at && record.phase !== "interrupted" && (
        <Typography sx={quiet}>Pending work is unknown.</Typography>
      )}
      <Typography sx={quiet}>{`Scope: ${str(mandate.scope)}`}</Typography>
      {record.mandate.objective && (
        <Typography
          sx={quiet}
        >{`Objective: ${record.mandate.objective.sense} ${metricLabel(rubric, record.mandate.objective.summary_id)}`}</Typography>
      )}
      {conditions.map((condition, index) => (
        <Typography key={index} sx={quiet}>{`Condition ${index + 1}: ${conditionLabel(condition, rubric)}`}</Typography>
      ))}
      {record.baseline && (
        <Box>
          <Typography variant="subtitle2">{`Baseline · run ${str(asRecord(record.baseline).run)}`}</Typography>
          {record.baseline.evidence?.map((each, index) => (
            <Evidence key={index} evidence={each} rubric={rubric} />
          ))}
        </Box>
      )}
      {record.attainment && (
        <Typography variant="subtitle2">
          Target met on try {record.attainment.try_number} · {record.attainment.assessment.at}
        </Typography>
      )}
      {record.last_assessment?.at && (
        <Interpretation a={record.last_assessment} title="Latest assessment" rubric={rubric} />
      )}
      {Array.isArray(record.limitations) && record.limitations.length > 0 && (
        <Typography sx={quiet}>{`Limitations: ${(record.limitations as unknown[]).map(shown).join("; ")}`}</Typography>
      )}
    </Box>
  );
}

/** One attempt: the proposal, the change actually made, the original lesson and dated reassessments in order. */
export function TrialDetails({
  each,
  change,
  status,
  rubric,
}: {
  each: Schema["Try"];
  change?: Change;
  status: string;
  rubric?: Schema["Rubric"];
}) {
  const assessments = [...(each.assessments ?? [])].sort((a, b) => a.at.localeCompare(b.at));
  const made = !each.change
    ? "none"
    : change
      ? change.diff?.map((delta) => `${delta.action} ${delta.path}`).join(", ") || "no file differences recorded"
      : null;
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.5 }}>
      <Typography variant="caption">
        {status}
        {each.basis ? ` · from ${each.basis}` : ""}
      </Typography>
      <Typography
        sx={{ ...quiet, whiteSpace: "pre-wrap" }}
      >{`Proposal: ${each.prescription || "none recorded"}`}</Typography>
      {each.reason && <Typography sx={quiet}>{`Reason: ${each.reason}`}</Typography>}
      {made !== null && <Typography sx={quiet}>{`Actual change: ${made}`}</Typography>}
      {(each.diagnostics ?? []).map((diagnostic, index) => (
        <Typography key={index} color="error" variant="caption">
          {"field" in diagnostic
            ? `${diagnostic.field} · ${diagnostic.message}`
            : "run" in diagnostic
              ? `Cause recorded in run ${diagnostic.run}`
              : diagnostic.message}
        </Typography>
      ))}
      {each.lesson && <Typography sx={quiet}>{`Original lesson: ${each.lesson}`}</Typography>}
      {assessments.map((item, index) => (
        <Interpretation
          key={item.at}
          a={item}
          title={index === 0 ? "Original assessment" : "Reassessment"}
          rubric={rubric}
        />
      ))}
    </Box>
  );
}
