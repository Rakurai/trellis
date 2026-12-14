import { Box, Tab, Tabs } from "@mui/material";
import { useState } from "react";
import { CreateProjectForm } from "./CreateProjectForm";
import { OpenProjectForm } from "./OpenProjectForm";

type Choice = "create" | "open";

/** The first screen with no project open: create a new project or open an existing one. */
export function ProjectChooser({ suggestedDirectory }: { suggestedDirectory: string }) {
  const [choice, setChoice] = useState<Choice>("create");
  return (
    <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center", p: 3 }}>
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
        <Tabs value={choice} onChange={(_event, value: Choice) => setChoice(value)} aria-label="Project choice">
          <Tab value="create" label="Create a project" />
          <Tab value="open" label="Open a project" />
        </Tabs>
        {choice === "create" ? (
          <CreateProjectForm suggestedDirectory={suggestedDirectory} />
        ) : (
          <OpenProjectForm suggestedDirectory={suggestedDirectory} />
        )}
      </Box>
    </Box>
  );
}
