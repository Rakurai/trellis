import { Alert, Box, Typography } from "@mui/material";
import type { OptimusFailure } from "./api/failureMessage";
import { StudioError } from "./queries";

/** A refusal in Optimus's words: category and code, then its message, then its guidance. Without Optimus's words, the message alone. */
export function FailureBlock({ message, optimus }: { message: string; optimus?: OptimusFailure | null }) {
  if (!optimus) return <Typography sx={{ fontSize: 13 }}>{message}</Typography>;
  const named = [
    optimus.iteration && `Iteration ${optimus.iteration}`,
    optimus.exploration && `Exploration ${optimus.exploration}`,
    optimus.run && `Run ${optimus.run}`,
  ].filter(Boolean);
  return (
    <Box>
      <Typography sx={{ fontSize: 13, fontWeight: 600 }}>{[optimus.category, optimus.code].filter(Boolean).join(" ")}</Typography>
      <Typography sx={{ fontSize: 13 }}>{message}</Typography>
      {named.length > 0 && <Typography sx={{ fontSize: 13 }}>{named.join(" · ")}</Typography>}
      {optimus.guidance && <Typography sx={{ fontSize: 13 }}>{optimus.guidance}</Typography>}
    </Box>
  );
}

/** The alert a failed read shows: Optimus's category, code, message and guidance when it gave them. */
export function FailureAlert({ error }: { error: Error }) {
  if (!(error instanceof StudioError) || !error.optimus) return <Alert severity="error">{error.message}</Alert>;
  return (
    <Alert severity="error">
      <FailureBlock message={error.message} optimus={error.optimus} />
    </Alert>
  );
}
