import { Box, Button, Chip, Typography } from "@mui/material";
import { ThemeProvider } from "@mui/material/styles";
import { useState } from "react";
import { App } from "../App";
import { theme } from "../theme";
import { demoMainPresentation } from "./PrepareMain";
import { DemoSession } from "./session";
import { DemoSessionContext } from "./sessionContext";

const BAR_HEIGHT = 40;

/** The demo's visible mode, always on screen, with the one action that starts the examples over. */
function DemoBar({ onReset }: { onReset: () => void }) {
  return (
    <Box
      component="section"
      aria-label="Demo session"
      sx={{
        height: BAR_HEIGHT,
        px: 2,
        display: "flex",
        alignItems: "center",
        gap: 1.5,
        bgcolor: "rgba(242,182,90,.1)",
        borderBottom: "1px solid rgba(242,182,90,.35)",
      }}
    >
      <Chip label="Demo" size="small" sx={{ height: 20, fontSize: 11, fontWeight: 700, letterSpacing: ".06em", textTransform: "uppercase", bgcolor: "warning.main", color: "#241705" }} />
      <Typography noWrap sx={{ flex: 1, minWidth: 0, fontSize: 12.5, color: "text.secondary" }}>
        Synthetic examples, kept in this browser tab only. Nothing here reaches a server, an engine or a project on disk.
      </Typography>
      <Button size="small" color="warning" variant="outlined" onClick={onReset} sx={{ flex: "none", height: 26, fontSize: 12 }}>
        Reset demo
      </Button>
    </Box>
  );
}

/**
 * The real studio application over the demo's in-memory studio, presenting Main through the demo's own workbench. `storage` holds the session, as the demo entry gives it the
 * tab's own storage, so a refresh returns to the same project, conversation and result. Reset starts the examples over.
 */
export function DemoApp({ storage }: { storage: Storage }) {
  const [session] = useState(() => new DemoSession(storage));
  const [starts, setStarts] = useState(0);
  function reset() {
    session.reset();
    window.history.replaceState(null, "", "/");
    setStarts((count) => count + 1);
  }
  return (
    <ThemeProvider theme={theme}>
      <Box sx={{ "--studio-viewport": `calc(100vh - ${BAR_HEIGHT}px)`, height: "100vh", display: "flex", flexDirection: "column", overflow: "hidden" }}>
        <DemoBar onReset={reset} />
        <Box sx={{ flex: 1, minHeight: 0, overflow: "auto" }}>
          <DemoSessionContext.Provider value={session}>
            <App key={starts} api={session.api} events={session.events} iterations={session.iterations} projects={session.directory} main={demoMainPresentation} />
          </DemoSessionContext.Provider>
        </Box>
      </Box>
    </ThemeProvider>
  );
}
