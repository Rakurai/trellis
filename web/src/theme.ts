import { createTheme } from "@mui/material/styles";

export const sidebarColor = "#1b1e1b";
const heading = { fontFamily: '"DM Sans", sans-serif', fontWeight: 700, letterSpacing: "-.025em" };
export const theme = createTheme({
  cssVariables: true,
  palette: {
    mode: "dark",
    primary: { main: "#d4f99a", contrastText: "#182113" },
    success: { main: "#6BD6A8" },
    warning: { main: "#F2B65A" },
    error: { main: "#FF8A80" },
    background: { default: "#151715", paper: "#212421" },
    text: { primary: "#f5f6f0", secondary: "#b2b7b0" },
    divider: "#393d38",
  },
  shape: { borderRadius: 8 },
  typography: {
    fontFamily: "Inter, system-ui, -apple-system, sans-serif",
    fontSize: 14,
    h4: heading,
    h5: heading,
    h6: heading,
    subtitle1: { ...heading, fontSize: 17 },
    subtitle2: { ...heading, fontSize: 16 },
    body1: { fontSize: 14 },
    button: { textTransform: "none" },
    caption: { fontSize: 12.5 },
    overline: { fontSize: 11, fontWeight: 600, letterSpacing: ".07em" },
  },
  components: {
    MuiPaper: { styleOverrides: { root: { backgroundImage: "none" } } },
    MuiButton: { defaultProps: { disableElevation: true } },
    MuiTextField: { defaultProps: { size: "small" } },
    MuiToggleButtonGroup: { defaultProps: { size: "small", color: "primary" } },
    MuiToggleButton: { styleOverrides: { root: { textTransform: "none" } }, defaultProps: { size: "small", color: "primary" } },
  },
});

/** The height the studio fills: the browser window, unless the page that hosts it keeps part of it for its own bar. */
export const viewportHeight = "var(--studio-viewport, 100vh)";

export const panel = { bgcolor: "background.paper", border: 1, borderColor: "divider", borderRadius: 1.5, p: 2 } as const;
export const quiet = { typography: "caption", color: "text.secondary" } as const;
export const sectionLabel = { typography: "overline", color: "text.secondary" } as const;
export const mono = { fontFamily: "'DM Mono', ui-monospace, Menlo, monospace", fontSize: 12 } as const;
