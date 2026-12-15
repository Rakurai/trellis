import { CssBaseline, ThemeProvider } from "@mui/material";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { ApiContext } from "./api/ApiContext";
import type { ApiClient } from "./api/client";
import { EventsContext, type OpenEventStream } from "./api/events";
import { StudioGate } from "./StudioGate";
import { theme } from "./theme";

export function App({ api, events = null }: { api: ApiClient; events?: OpenEventStream | null }) {
  const [queries] = useState(() => new QueryClient({ defaultOptions: { queries: { retry: false } } }));
  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      <ApiContext.Provider value={api}>
        <EventsContext.Provider value={events}>
          <QueryClientProvider client={queries}>
            <BrowserRouter>
              <Routes>
                <Route path="*" element={<StudioGate />} />
              </Routes>
            </BrowserRouter>
          </QueryClientProvider>
        </EventsContext.Provider>
      </ApiContext.Provider>
    </ThemeProvider>
  );
}
