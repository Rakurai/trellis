import { Alert, Box, CircularProgress } from "@mui/material";
import { Navigate, Route, Routes, useParams } from "react-router-dom";
import { ProjectChooser } from "./ProjectChooser";
import { type ProjectView, useStudio } from "./studio";
import { Workspace } from "./Workspace";

/** Shows the create-or-open chooser while no project is open, and the workspace at the address's location once one is. */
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
  const { project, location, open_failure, suggested_directory } = studio.data;
  if (!project) return <ProjectChooser suggestedDirectory={suggested_directory} openFailure={open_failure} />;
  return (
    <Routes>
      <Route path="/" element={<Navigate to={`/${location ?? "integration"}`} replace />} />
      <Route path="/integration" element={<Workspace project={project} location="integration" />} />
      <Route path="/forks/:forkId" element={<ForkRoute project={project} />} />
      <Route path="/results/:attemptId" element={<ResultWorkspace project={project} />} />
      <Route path="/main/revisions/:number" element={<RevisionWorkspace project={project} />} />
      <Route path="*" element={<Workspace project={project} location={null} />} />
    </Routes>
  );
}

function ForkRoute({ project }: { project: ProjectView }) {
  const { forkId = "" } = useParams();
  return <Workspace key={forkId} project={project} location={null} forkId={forkId} />;
}

function ResultWorkspace({ project }: { project: ProjectView }) {
  const { attemptId = "" } = useParams();
  return <Workspace project={project} location={`results/${attemptId}`} />;
}

function RevisionWorkspace({ project }: { project: ProjectView }) {
  const { number = "" } = useParams();
  return <Workspace project={project} location={`main/revisions/${number}`} />;
}
