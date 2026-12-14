import { Alert, Box, CircularProgress } from "@mui/material";
import { ProjectChooser } from "./ProjectChooser";
import { useStudio } from "./studio";
import { Workspace } from "./Workspace";

/** Shows the create-or-open chooser while no project is open, and the workspace once one is. */
export function StudioGate() {
  const studio = useStudio();
  if (studio.isPending) {
    return (
      <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center" }}>
        <CircularProgress aria-label="Loading studio" />
      </Box>
    );
  }
  if (studio.isError) return <Alert severity="error">{studio.error.message}</Alert>;
  const { project, suggested_directory } = studio.data;
  return project ? <Workspace project={project} /> : <ProjectChooser suggestedDirectory={suggested_directory} />;
}
