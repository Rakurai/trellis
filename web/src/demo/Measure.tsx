import { Box, Button, Typography } from "@mui/material";
import { useQueryClient } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";
import { iterationKey } from "../iteration";
import { quiet } from "../MainDraft";
import { MEASUREMENTS } from "./measurements";
import { useSession } from "./sessionContext";

/**
 * The ways to ask for a measurement of the open result, offered with its assessment. Each is used once; each adds one observation
 * to the card and keeps the earlier ones. A result that kept no picture has nothing to measure. Nothing is rendered or published.
 */
export function MeasureResult({ attemptId }: { attemptId: string }) {
  const session = useSession();
  const queries = useQueryClient();
  const possible = useSyncExternalStore(session.subscribe, () => session.canMeasure(attemptId));
  const asked = useSyncExternalStore(session.subscribe, () => session.measured(attemptId));
  if (!possible) return null;
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.75, mt: 1 }}>
      <Box sx={{ display: "flex", flexWrap: "wrap", gap: 0.75 }}>
        {MEASUREMENTS.map((measurement) => (
          <Button
            key={measurement.id}
            size="small"
            variant="outlined"
            color="inherit"
            disabled={asked.includes(measurement.id)}
            onClick={() => {
              session.measure(attemptId, measurement.id);
              void queries.invalidateQueries({ queryKey: [...iterationKey, attemptId] });
            }}
            sx={{ textTransform: "none", fontSize: 12.5 }}
          >
            {measurement.button}
          </Button>
        ))}
      </Box>
      <Typography sx={{ ...quiet, fontSize: 12 }}>Measuring does not render anything or change Main.</Typography>
    </Box>
  );
}
