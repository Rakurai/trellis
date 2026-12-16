import { Box, Typography } from "@mui/material";
import type { components } from "./api/schema";
import { scopeLabel, VERDICT_WORDS } from "./ResultView";

type RevisionView = components["schemas"]["RevisionView"];

/** The check verdicts followed by the optional targets the result missed, as the acceptance region and the revision view both show them. */
export function VerdictList({
  verdicts,
  missed,
}: {
  verdicts: RevisionView["verdicts"];
  missed: RevisionView["missed_optional_targets"];
}) {
  return (
    <Box component="ul" sx={{ m: 0, pl: 2 }}>
      {verdicts.map((check) => (
        <Typography component="li" key={`${check.check_id}/${check.slot_id}`} sx={{ fontSize: 13 }}>
          {check.label}, {check.kind}, {scopeLabel(check.slot_id)}: {VERDICT_WORDS[check.verdict]}
        </Typography>
      ))}
      {missed.map((miss) => (
        <Typography component="li" key={`missed/${miss.check_id}/${miss.slot_id}`} sx={{ fontSize: 13 }}>
          Missed optional target: {miss.label}, {scopeLabel(miss.slot_id)}: {miss.cause === "failed" ? "failed" : "missing evidence"}
        </Typography>
      ))}
    </Box>
  );
}
