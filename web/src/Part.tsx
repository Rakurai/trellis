import { Box, Typography } from "@mui/material";
import type { ReactNode } from "react";
import { sectionLabel } from "./theme";

/** One labelled part of a card; a string child is set as ordinary text. */
export function Part({ name, children }: { name: string; children: ReactNode }) {
  return (
    <Box component="section" aria-label={name}>
      <Typography component="h3" sx={{ ...sectionLabel, mb: 0.5 }}>{name}</Typography>
      {typeof children === "string" ? <Typography sx={{ fontSize: 13.5, whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{children}</Typography> : children}
    </Box>
  );
}
