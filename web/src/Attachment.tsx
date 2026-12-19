import { Box, Typography } from "@mui/material";
import { useState } from "react";
import { quiet } from "./theme";

/** The stored file of an attachment as a thumbnail; a file that is not an image shows its name. */
export function AttachmentThumb({ id, name }: { id: string; name?: string }) {
  const [broken, setBroken] = useState(false);
  if (broken) return <Typography sx={{ ...quiet, p: "4px 8px", border: "1px solid #2A2E35", borderRadius: "6px" }}>{name ?? "File"}</Typography>;
  return (
    <Box
      component="img"
      src={`/api/project/attachments/${id}`}
      alt={name ?? "Attachment"}
      onError={() => setBroken(true)}
      sx={{ height: 56, maxWidth: 120, objectFit: "cover", borderRadius: "6px", display: "block" }}
    />
  );
}
