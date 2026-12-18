import { Alert, Box, CircularProgress } from "@mui/material";
import { matchPath, Navigate, Route, Routes, useLocation, useParams } from "react-router-dom";
import { ProjectChooser } from "./ProjectChooser";
import { type ProjectView, useStudio } from "./studio";
import { Workspace } from "./Workspace";
import { NamedProjectChooser } from "./NamedProjectChooser";
import { useProjectDirectory } from "./projects";
import { viewportHeight } from "./theme";

/** Shows the create-or-open chooser while no project is open, and the workspace at the address's location once one is. */
export function StudioGate() {
  const studio = useStudio();
  const directory = useProjectDirectory();
  const { pathname } = useLocation();
  if (studio.isPending) {
    return (
      <Box sx={{ minHeight: viewportHeight, display: "grid", placeItems: "center" }}>
        <CircularProgress aria-label="Loading studio" />
      </Box>
    );
  }
  if (studio.isError) return <Alert severity="error">{studio.error.message}</Alert>;
  const { project, location, open_failure, suggested_directory } = studio.data;
  // A browse address is read from the address alone. Its Workspace is the same element as Integration's, so moving
  // between them keeps the workspace regions in place instead of remounting them.
  const experiment = matchPath("/runs/:runId/experiments/:commit", pathname);
  const baseline = matchPath("/runs/:runId/baseline", pathname);
  const run = matchPath("/runs/:runId", pathname);
  const browse = experiment
    ? { runId: experiment.params.runId ?? "", commit: experiment.params.commit ?? null, baseline: false }
    : baseline
      ? { runId: baseline.params.runId ?? "", commit: null, baseline: true }
      : run
        ? { runId: run.params.runId ?? "", commit: null, baseline: false }
        : undefined;
  if (!project)
    return directory ? (
      <NamedProjectChooser directory={directory} />
    ) : (
      <ProjectChooser suggestedDirectory={suggested_directory} openFailure={open_failure} />
    );
  // A read-only project has one workspace for every address: Studio-only addresses (a fork, a result, a Main revision) are
  // never read, and the same element stays mounted so the project's explanation is not rebuilt as the address changes.
  if (project.read_only) {
    return (
      <Routes>
        <Route path="/" element={<Navigate to={`/${location ?? "integration"}`} replace />} />
        <Route path="*" element={<Workspace project={project} location={pathname === "/integration" ? "integration" : null} browse={browse} />} />
      </Routes>
    );
  }
  return (
    <Routes>
      <Route path="/" element={<Navigate to={`/${location ?? "integration"}`} replace />} />
      <Route path="/integration" element={<Workspace project={project} location="integration" />} />
      <Route path="/forks/:forkId" element={<ForkRoute project={project} />} />
      <Route path="/integrations/:integrationId" element={<IntegrationRoute project={project} />} />
      <Route path="/results/:attemptId" element={<ResultWorkspace project={project} />} />
      <Route path="/main/revisions/:number" element={<RevisionWorkspace project={project} />} />
      <Route path="/runs/:runId" element={<Workspace project={project} location={null} browse={browse} />} />
      <Route path="/runs/:runId/baseline" element={<Workspace project={project} location={null} browse={browse} />} />
      <Route path="/runs/:runId/experiments/:commit" element={<Workspace project={project} location={null} browse={browse} />} />
      <Route path="*" element={<Workspace project={project} location={null} />} />
    </Routes>
  );
}

function ForkRoute({ project }: { project: ProjectView }) {
  const { forkId = "" } = useParams();
  return <Workspace key={forkId} project={project} location={null} forkId={forkId} />;
}

function IntegrationRoute({ project }: { project: ProjectView }) {
  const { integrationId = "" } = useParams();
  return <Workspace key={integrationId} project={project} location={null} integrationId={integrationId} />;
}

function ResultWorkspace({ project }: { project: ProjectView }) {
  const { attemptId = "" } = useParams();
  return <Workspace project={project} location={`results/${attemptId}`} />;
}

function RevisionWorkspace({ project }: { project: ProjectView }) {
  const { number = "" } = useParams();
  return <Workspace project={project} location={`main/revisions/${number}`} />;
}
