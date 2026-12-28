import { Alert, Box, CircularProgress, CssBaseline, ThemeProvider } from "@mui/material";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { ApiContext } from "./api/ApiContext";
import type { ApiClient } from "./api/client";
import { EventsContext, type OpenEventStream } from "./api/events";
import { Chooser } from "./Chooser";
import { useBranches, useStudio } from "./queries";
import { theme, viewportHeight } from "./theme";
import { createUnsentStore, UnsentContext } from "./unsent";
import { Workspace } from "./Workspace";

/** The chooser while no project is open; once one is, the workspace at the branch the address names. */
function Gate() {
  const studio = useStudio();
  if (studio.isPending) {
    return (
      <Box sx={{ minHeight: viewportHeight, display: "grid", placeItems: "center" }}>
        <CircularProgress aria-label="Loading studio" />
      </Box>
    );
  }
  if (studio.isError) return <Alert severity="error">{studio.error.message}</Alert>;
  const { project, open_failure, suggested_directory, missing_settings } = studio.data;
  if (!project) return <Chooser suggestedDirectory={suggested_directory} openFailure={open_failure} />;
  return (
    <Routes>
      <Route path="/branch/*" element={<Workspace project={project} missingSettings={missing_settings} />} />
      <Route path="*" element={<OpenDefault />} />
    </Routes>
  );
}

/** Opens the default branch Optimus names, once the list is read. */
function OpenDefault() {
  const branches = useBranches();
  if (branches.isError) return <Alert severity="error">{branches.error.message}</Alert>;
  if (!branches.data) return <CircularProgress aria-label="Loading branches" sx={{ m: 2 }} />;
  return <Navigate to={`/branch/${branches.data.default_branch}`} replace />;
}

/** `events` opens the project event stream; left out, the page shows what it read and does not follow changes. */
export function App({ api, events = null }: { api: ApiClient; events?: OpenEventStream | null }) {
  const [queries] = useState(() => new QueryClient({ defaultOptions: { queries: { retry: false } } }));
  const [unsent] = useState(createUnsentStore);
  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      <ApiContext.Provider value={api}>
        <EventsContext.Provider value={events}>
          <UnsentContext.Provider value={unsent}>
            <QueryClientProvider client={queries}>
              <BrowserRouter>
                <Gate />
              </BrowserRouter>
            </QueryClientProvider>
          </UnsentContext.Provider>
        </EventsContext.Provider>
      </ApiContext.Provider>
    </ThemeProvider>
  );
}
