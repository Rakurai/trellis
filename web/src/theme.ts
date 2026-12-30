import { createTheme } from "@mui/material/styles";

/** Stock MUI dark theme with a restrained primary; retained controls take their look from defaultProps. */
export const theme = createTheme({
  cssVariables: true,
  palette: {
    mode: "dark",
    primary: { main: "#90CAF9" },
    success: { main: "#6BD6A8" },
    warning: { main: "#F2B65A" },
    error: { main: "#FF8A80" },
    background: { default: "#101114", paper: "#1C1F24" },
    text: { primary: "#E6E8EB", secondary: "#A9AFB8" },
    divider: "#2A2E35",
  },
  shape: { borderRadius: 8 },
  typography: {
    fontFamily: "Inter, system-ui, -apple-system, sans-serif",
    fontSize: 13,
    button: { textTransform: "none" },
    caption: { fontSize: 12.5 },
    overline: { fontSize: 11, fontWeight: 600, letterSpacing: ".07em" },
  },
  components: {
    MuiButton: { defaultProps: { disableElevation: true } },
    MuiTextField: { defaultProps: { size: "small" } },
    MuiToggleButtonGroup: { defaultProps: { size: "small", color: "primary" } },
    MuiToggleButton: { defaultProps: { size: "small", color: "primary" } },
  },
});

/** The height the studio fills: the browser window, unless the page that hosts it keeps part of it for its own bar. */
export const viewportHeight = "var(--studio-viewport, 100vh)";

export const panel = { bgcolor: "background.paper", border: 1, borderColor: "divider", borderRadius: 1, p: 2 } as const;
export const quiet = { typography: "caption", color: "text.secondary" } as const;
export const sectionLabel = { typography: "overline", color: "text.secondary" } as const;
export const mono = { fontFamily: "'JetBrains Mono', ui-monospace, Menlo, monospace", fontSize: 12 } as const;
