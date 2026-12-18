import { Box, Typography } from "@mui/material";
import type { components } from "./api/schema";

type CheckSummary = components["schemas"]["CheckSummary"];

/** One check as the engine recorded it across the outputs: its status and how many outputs passed, failed or were unverified. */
export function checkWords(name: string, summary: CheckSummary): string {
  return `${name}: ${summary.status} (${summary.passed} passed, ${summary.failed} failed, ${summary.unverified} unverified)`;
}

/** The engine's own checks for a result, exactly as recorded; nothing is computed here, so no checks means none are listed. */
export function RecordedChecks({ checks }: { checks: Record<string, CheckSummary> }) {
  const entries = Object.entries(checks);
  return entries.length === 0 ? (
    <Typography sx={{ fontSize: 13 }}>The engine recorded no checks.</Typography>
  ) : (
    <Box component="ul" aria-label="Recorded checks" sx={{ m: 0, pl: 2 }}>
      {entries.map(([name, summary]) => (
        <Typography component="li" key={name} sx={{ fontSize: 13 }}>
          {checkWords(name, summary)}
        </Typography>
      ))}
    </Box>
  );
}
