import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClientProvider } from "@tanstack/react-query";
import { CssBaseline, ThemeProvider } from "@mui/material";
import "./fonts.css";
import { theme } from "./theme";
import { App } from "./App";
import { studioQueries } from "./studio";
const queries = studioQueries();
createRoot(document.getElementById("root")!).render(
  <StrictMode><ThemeProvider theme={theme}><CssBaseline/><QueryClientProvider client={queries}><App/></QueryClientProvider></ThemeProvider></StrictMode>
);
