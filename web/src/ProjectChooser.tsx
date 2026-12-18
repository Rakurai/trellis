import { Alert, Box, Tab, Tabs } from "@mui/material";
import { useState } from "react";
import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";
import { ProjectPathForm } from "./ProjectPathForm";
import type { StudioView } from "./studio";
import { viewportHeight } from "./theme";

type Choice = "create" | "open";

/** The first screen with no project open: create a new project or open an existing one. */
export function ProjectChooser({
  suggestedDirectory,
  openFailure,
}: {
  suggestedDirectory: string;
  /** Why the project the studio tried to open at startup could not be opened, in the studio's words. */
  openFailure: StudioView["open_failure"];
}) {
  const [choice, setChoice] = useState<Choice>("create");
  const api = useApi();
  return (
    <Box sx={{ minHeight: viewportHeight, display: "grid", placeItems: "center", p: 3 }}>
      <Box
        sx={{
          width: 520,
          maxWidth: "100%",
          display: "flex",
          flexDirection: "column",
          gap: 2,
          p: 3,
          bgcolor: "background.paper",
          border: 1,
          borderColor: "divider",
          borderRadius: "10px",
        }}
      >
        {openFailure && <Alert severity="error">{openFailure.message}</Alert>}
        <Tabs value={choice} onChange={(_event, value: Choice) => setChoice(value)} aria-label="Project choice">
          <Tab value="create" label="Create a project" />
          <Tab value="open" label="Open a project" />
        </Tabs>
        {choice === "create" ? (
          <ProjectPathForm
            key="create"
            suggestedDirectory={suggestedDirectory}
            submitLabel="Create project"
            request={async (directory) => {
              const { data, error } = await api.POST("/api/projects", { body: { directory } });
              if (data) return data;
              throw new Error(failureMessage(error, "The studio could not create the project."));
            }}
          />
        ) : (
          <ProjectPathForm
            key="open"
            suggestedDirectory={suggestedDirectory}
            submitLabel="Open project"
            request={async (directory) => {
              const { data, error } = await api.POST("/api/projects/open", { body: { directory } });
              if (data) return data;
              throw new Error(failureMessage(error, "The studio could not open the project."));
            }}
          />
        )}
      </Box>
    </Box>
  );
}
