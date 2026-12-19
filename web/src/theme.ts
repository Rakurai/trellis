import { createTheme } from "@mui/material/styles";

/** Dark theme following the Round 2 boards in docs/design/mockups. */
export const theme = createTheme({
  palette: {
    mode: "dark",
    primary: { main: "#7AA7FF", contrastText: "#0B1428" },
    success: { main: "#6BD6A8" },
    warning: { main: "#F2B65A" },
    error: { main: "#FF8A80" },
    background: { default: "#101114", paper: "#1C1F24" },
    text: { primary: "#E6E8EB", secondary: "#A9AFB8" },
    divider: "#2A2E35",
  },
  shape: { borderRadius: 8 },
  typography: { fontFamily: "Inter, system-ui, -apple-system, sans-serif", fontSize: 13 },
});

/** The height the studio fills: the browser window, unless the page that hosts it keeps part of it for its own bar. */
export const viewportHeight = "var(--studio-viewport, 100vh)";

export const panel = { bgcolor: "#1C1F24", border: "1px solid #2A2E35", borderRadius: "10px", p: 2 } as const;
export const quiet = { fontSize: 12.5, color: "text.secondary" } as const;
export const sectionLabel = { fontSize: 11, fontWeight: 600, letterSpacing: ".07em", textTransform: "uppercase", color: "#9097A1" } as const;
export const mono = { fontFamily: "'JetBrains Mono', ui-monospace, Menlo, monospace", fontSize: 12 } as const;
