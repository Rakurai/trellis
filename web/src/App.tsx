import { CssBaseline, ThemeProvider } from "@mui/material";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { ApiContext } from "./api/ApiContext";
import type { ApiClient } from "./api/client";
import { EventsContext, type OpenEventStream } from "./api/events";
import { IterationContext, type IterationSource } from "./iteration";
import { type MainPresentation, MainPresentationContext } from "./mainPresentation";
import { type ProjectDirectory, ProjectDirectoryContext } from "./projects";
import { StudioGate } from "./StudioGate";
import { theme } from "./theme";

/**
 * `iterations` is the producer's iteration source; left out, the studio stays disconnected from it and shows nothing about it.
 * `projects` replaces the path chooser by a directory of named projects; left out, the regular chooser stays.
 * `main` presents Main's working place under the name Main with its own workbench; left out, the Integration workspace stays.
 */
export function App({
  api,
  events = null,
  iterations = null,
  projects = null,
  main = null,
}: {
  api: ApiClient;
  events?: OpenEventStream | null;
  iterations?: IterationSource | null;
  projects?: ProjectDirectory | null;
  main?: MainPresentation | null;
}) {
  const [queries] = useState(() => new QueryClient({ defaultOptions: { queries: { retry: false } } }));
  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      <ApiContext.Provider value={api}>
        <EventsContext.Provider value={events}>
          <IterationContext.Provider value={iterations}>
            <ProjectDirectoryContext.Provider value={projects}>
              <MainPresentationContext.Provider value={main}>
                <QueryClientProvider client={queries}>
                  <BrowserRouter>
                    <Routes>
                      <Route path="*" element={<StudioGate />} />
                    </Routes>
                  </BrowserRouter>
                </QueryClientProvider>
              </MainPresentationContext.Provider>
            </ProjectDirectoryContext.Provider>
          </IterationContext.Provider>
        </EventsContext.Provider>
      </ApiContext.Provider>
    </ThemeProvider>
  );
}
