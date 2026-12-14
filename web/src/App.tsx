import { CssBaseline, ThemeProvider } from "@mui/material";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { ApiContext } from "./api/ApiContext";
import type { ApiClient } from "./api/client";
import { StudioGate } from "./StudioGate";
import { theme } from "./theme";

export function App({ api }: { api: ApiClient }) {
  const [queries] = useState(() => new QueryClient({ defaultOptions: { queries: { retry: false } } }));
  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      <ApiContext.Provider value={api}>
        <QueryClientProvider client={queries}>
          <BrowserRouter>
            <Routes>
              <Route path="*" element={<StudioGate />} />
            </Routes>
          </BrowserRouter>
        </QueryClientProvider>
      </ApiContext.Provider>
    </ThemeProvider>
  );
}
