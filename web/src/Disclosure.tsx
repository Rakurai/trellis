import { Box, Button } from "@mui/material";
import { type ReactNode, useId, useState } from "react";

/** Detail kept out of the way until asked for: one button that says what it opens and whether it is open, and the detail beneath it. */
export function Disclosure({ label, children, defaultOpen = false }: { label: string; children: ReactNode; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  const panel = useId();
  return (
    <Box sx={{ mt: 1.5 }}>
      <Button
        size="small"
        color="inherit"
        aria-expanded={open}
        aria-controls={open ? panel : undefined}
        onClick={() => setOpen(!open)}
        sx={{ color: "text.secondary", fontSize: 12.5, textTransform: "none", px: 0.5 }}
      >
        <Box component="span" aria-hidden sx={{ display: "inline-block", width: 14, transform: open ? "rotate(90deg)" : "none" }}>
          ›
        </Box>
        {label}
      </Button>
      {open && (
        <Box id={panel} sx={{ mt: 1, pl: 1.5, borderLeft: "2px solid #2A2E35" }}>
          {children}
        </Box>
      )}
    </Box>
  );
}
