import { Box, Button, Checkbox, Chip, FormControlLabel, Typography } from "@mui/material";
import { ThemeProvider } from "@mui/material/styles";
import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { App } from "../App";
import { theme } from "../theme";
import { demoMainPresentation } from "./PrepareMain";
import { createUnsentStore, UnsentContext } from "../unsent";
import { type Clock, DemoSession, type Script } from "./session";
import { DemoSessionContext } from "./sessionContext";

const BAR_HEIGHT = 40;

const SIMULATIONS: { key: keyof Script; label: string }[] = [
  { key: "fail", label: "Next run fails" },
  { key: "moved", label: "Main moved during next run" },
];

/**
 * What the next run is scripted to do, offered only once Main has a revision to run on. Each choice applies to the next run only and
 * clears itself. It lives in the demo's bar, apart from Studio's own controls, so it is never mistaken for something Studio offers.
 */
function Simulation({ session }: { session: DemoSession }) {
  const established = useSyncExternalStore(session.subscribe, () => session.mainNow() !== null);
  const script = useSyncExternalStore(session.subscribe, session.script);
  if (!established) return null;
  return (
    <Box role="group" aria-label="Simulate the next run" sx={{ flex: "none", display: "flex", alignItems: "center", gap: 1.5 }}>
      {SIMULATIONS.map(({ key, label }) => (
        <FormControlLabel
          key={key}
          sx={{ m: 0 }}
          control={<Checkbox size="small" checked={script[key]} onChange={(event) => session.setScript(key, event.target.checked)} sx={{ p: 0.5 }} />}
          label={<Typography sx={{ fontSize: 12, whiteSpace: "nowrap" }}>{label}</Typography>}
        />
      ))}
    </Box>
  );
}

/** The demo's visible mode, always on screen, with the next run's simulation and the one action that starts the examples over. */
function DemoBar({ session, onReset }: { session: DemoSession; onReset: () => void }) {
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
      <Simulation session={session} />
      <Button size="small" color="warning" variant="outlined" onClick={onReset} sx={{ flex: "none", height: 26, fontSize: 12 }}>
        Reset demo
      </Button>
    </Box>
  );
}

/** The demo's own pace: one simulated arrival about every second and a half. */
export const slowClock: Clock = {
  every: (callback) => {
    const timer = window.setInterval(callback, 1500);
    return () => window.clearInterval(timer);
  },
};

/**
 * The real studio application over the demo's in-memory studio, presenting Main through the demo's own workbench. `storage` holds the session, as the demo entry gives it the
 * tab's own storage, so a refresh returns to the same project, conversation and result. Reset starts the examples over.
 */
export function DemoApp({ storage, clock = slowClock }: { storage: Storage; clock?: Clock }) {
  const [session] = useState(() => new DemoSession(storage));
  const [unsent] = useState(createUnsentStore);
  const presentation = useMemo(() => demoMainPresentation(session), [session]);
  // The session follows the clock only while work is running, and lets it go when the demo closes.
  useEffect(() => {
    session.attach(clock);
    return () => session.detach();
  }, [session, clock]);
  const [starts, setStarts] = useState(0);
  function reset() {
    session.reset();
    window.history.replaceState(null, "", "/");
    setStarts((count) => count + 1);
  }
  return (
    <ThemeProvider theme={theme}>
      <Box sx={{ "--studio-viewport": `calc(100vh - ${BAR_HEIGHT}px)`, height: "100vh", display: "flex", flexDirection: "column", overflow: "hidden" }}>
        <DemoBar session={session} onReset={reset} />
        <Box sx={{ flex: 1, minHeight: 0, overflow: "auto" }}>
          <DemoSessionContext.Provider value={session}>
            <UnsentContext.Provider value={unsent}>
              <App key={starts} api={session.api} events={session.events} iterations={session.iterations} projects={session.directory} main={presentation} />
            </UnsentContext.Provider>
          </DemoSessionContext.Provider>
        </Box>
      </Box>
    </ThemeProvider>
  );
}
