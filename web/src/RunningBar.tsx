import { Typography } from "@mui/material";
import { useElapsed } from "./OpenCard";

export function RunningBar({ startedAt }: { startedAt: string }) {
  const elapsed = useElapsed(startedAt);
  return <Typography role="status" sx={{ fontSize: 14, fontWeight: 600, color: "warning.main" }}>{`Working, ${elapsed}`}</Typography>;
}
