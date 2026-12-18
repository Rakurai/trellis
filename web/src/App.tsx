import { CssBaseline, ThemeProvider } from "@mui/material";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { ApiContext } from "./api/ApiContext";
import type { ApiClient } from "./api/client";
import { EventsContext, type OpenEventStream } from "./api/events";
import { IterationContext, type IterationSource } from "./iteration";
import { StudioGate } from "./StudioGate";
import { theme } from "./theme";

/** `iterations` is the producer's iteration source; left out, the studio stays disconnected from it and shows nothing about it. */
export function App({
  api,
  events = null,
  iterations = null,
}: {
  api: ApiClient;
  events?: OpenEventStream | null;
  iterations?: IterationSource | null;
}) {
  const [queries] = useState(() => new QueryClient({ defaultOptions: { queries: { retry: false } } }));
  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      <ApiContext.Provider value={api}>
        <EventsContext.Provider value={events}>
          <IterationContext.Provider value={iterations}>
            <QueryClientProvider client={queries}>
              <BrowserRouter>
                <Routes>
                  <Route path="*" element={<StudioGate />} />
                </Routes>
              </BrowserRouter>
            </QueryClientProvider>
          </IterationContext.Provider>
        </EventsContext.Provider>
      </ApiContext.Provider>
    </ThemeProvider>
  );
}
