import { Alert, Box, Chip, CircularProgress, IconButton, Link, SvgIcon, Typography } from "@mui/material";
import { useMutation } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link as RouterLink } from "react-router-dom";
import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";
import { AllProjectsButton } from "./AllProjectsButton";
import { ApprovalPanel } from "./ApprovalPanel";
import { useAttempt } from "./attempts";
import { sectionLabel } from "./browseStyles";
import { ConversationThread } from "./Conversation";
import { ForkMain } from "./ForkWorkspace";
import { type ListedFork, useFork, useForkList } from "./forkQueries";
import { Proposal } from "./Proposal";
import { useProjectEvents } from "./projectEvents";
import { References } from "./References";
import { useMainPresentation } from "./mainPresentation";
import { RunList, RunsBody, type RunSelection } from "./RunThreads";
import { useRunList } from "./runQueries";
import { RevisionPanel, useRevision } from "./MainRevision";
import { ResultView } from "./ResultView";
import type { MainSummary, ProjectView } from "./studio";
import { viewportHeight } from "./theme";

/**
 * The Round 2 laptop layout: project sidebar, workspace and conversation side by side. A read-only project (an external target
 * opened for browsing) gets no conversation, event stream or Studio-only read, whatever the address.
 */
export function Workspace(props: { project: ProjectView; location: string | null; forkId?: string; integrationId?: string; browse?: RunSelection }) {
  return props.project.read_only ? <ReadOnlyWorkspace project={props.project} location={props.location} browse={props.browse} /> : <StudioWorkspace {...props} />;
}

/**
 * Why a read-only project offers no Studio action, and what it does offer. It is the only explanation on the page. A comparison
 * screen gets the one-line form so the explanation does not crowd out the comparison.
 */
function ReadOnlyNotice({ compact }: { compact: boolean }) {
  return (
    <Alert role="status" aria-label="Read-only project" severity="info" sx={{ m: 2, mb: 0, py: compact ? 0 : undefined }}>
      {compact
        ? "This project is read-only: opened for browsing. Starting work and editing need a Studio project."
        : "This project is read-only: it was opened for browsing. You can view its recorded runs, experiments and comparisons; starting work, messages, references and other edits need a Studio project."}
    </Alert>
  );
}

/** What the page says before a run is chosen: where the recorded runs are, or that the project records none. It selects nothing. */
function ChooseRun() {
  const runs = useRunList();
  if (runs.isPending) return <CircularProgress aria-label="Loading runs" sx={{ display: "block", m: 3 }} />;
  if (runs.isError) return <Alert severity="error" sx={{ m: 3 }}>{runs.error.message}</Alert>;
  return (
    <Typography sx={{ p: 3, fontSize: 14, color: "text.secondary" }}>
      {runs.data.length === 0 ? "This project records no runs yet." : "Choose a recorded run in the sidebar to see its experiments and comparisons."}
    </Typography>
  );
}

/** The sidebar and the browse pages of a read-only project. Nothing here reads or writes Studio state. */
function ReadOnlyWorkspace({ project, location, browse }: { project: ProjectView; location: string | null; browse?: RunSelection }) {
  const [sidebarOpen, setSidebarOpen] = useState(true);
  return (
    <Box sx={{ height: viewportHeight, display: "flex", overflow: "hidden", bgcolor: "#101114" }}>
      <Sidebar project={project} location={location} forkId={undefined} runId={browse?.runId} open={sidebarOpen} onToggle={() => setSidebarOpen((v) => !v)} />
      <Box component="main" sx={{ flex: "1 1 560px", minWidth: 0, display: "flex", flexDirection: "column", bgcolor: "#16181C" }}>
        <Box sx={{ flex: "none", minHeight: 56, px: 3, py: "10px", display: "flex", alignItems: "center", borderBottom: "1px solid #23262C" }}>
          <Typography component="h1" noWrap sx={{ fontSize: 19, fontWeight: 650, letterSpacing: "-.01em" }}>
            {project.name}
          </Typography>
        </Box>
        <ReadOnlyNotice compact={browse !== undefined && (browse.commit !== null || browse.baseline)} />
        <Box sx={{ flex: 1, minHeight: 0, overflow: "auto" }}>{browse !== undefined ? <RunsBody selection={browse} /> : <ChooseRun />}</Box>
      </Box>
    </Box>
  );
}

function StudioWorkspace({
  project,
  location,
  forkId,
  integrationId,
  browse,
}: {
  project: ProjectView;
  location: string | null;
  forkId?: string;
  integrationId?: string;
  browse?: RunSelection;
}) {
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [conversationOpen, setConversationOpen] = useState(true);
  useProjectEvents();
  // The displayed version is the workspace's to hold: the proposal region shows it and the conversation can open one into it.
  const [selected, setSelected] = useState<string | null>(null);
  const presentation = useMainPresentation();
  // A fork's location is recorded only once the studio has shown that the fork exists.
  const fork = useFork(forkId ?? null);
  const integrations = presentation?.integrations;
  const viewed = integrationId !== undefined ? (integrations ? `integrations/${integrationId}` : null) : forkId === undefined ? location : fork.data ? `forks/${forkId}` : null;
  return (
    <Box
      sx={{
        height: viewportHeight,
        display: "flex",
        overflow: "hidden",
        bgcolor: "#101114",
      }}
    >
      <Sidebar project={project} location={location} forkId={forkId} integrationId={integrationId} runId={browse?.runId} open={sidebarOpen} onToggle={() => setSidebarOpen((v) => !v)} />
      <Main project={project} location={viewed} forkId={forkId} integrationId={integrationId} browse={browse} selected={selected} onSelect={setSelected} />
      {browse === undefined && (forkId === undefined || fork.data) && (
        <Conversation
          open={conversationOpen}
          onToggle={() => setConversationOpen((v) => !v)}
          onOpenVersion={setSelected}
          forkId={forkId}
          integrationId={integrations ? integrationId : undefined}
          title={integrationId !== undefined && integrations ? integrations.title(integrationId) : (fork.data?.title ?? presentation?.name ?? "Integration")}
        />
      )}
    </Box>
  );
}

const COLLAPSED = 48;
const RESULT_PREFIX = "results/";
const REVISION_PREFIX = "main/revisions/";
const ORIGIN_ID_LENGTH = 8;

/** How Main reads in the sidebar and header: its latest revision, or empty. An unreadable Main shows the studio's message. */
function mainWords(main: MainSummary): string {
  switch (main.kind) {
    case "empty":
      return "Main · empty";
    case "revisions":
      return `Main · revision ${main.latest_revision}`;
    case "unreadable":
      return main.message;
  }
}

/** A chevron that points toward the edge the panel collapses to (or opens from). */
function Chevron({ direction }: { direction: "left" | "right" }) {
  return (
    <SvgIcon fontSize="small">
      <path d={direction === "left" ? "M15.41 7.41 14 6l-6 6 6 6 1.41-1.41L10.83 12z" : "M8.59 16.59 10 18l6-6-6-6-1.41 1.41L13.17 12z"} />
    </SvgIcon>
  );
}

function PanelToggle({ label, expanded, direction, onToggle }: { label: string; expanded: boolean; direction: "left" | "right"; onToggle: () => void }) {
  return (
    <IconButton aria-label={label} aria-expanded={expanded} onClick={onToggle} size="small" sx={{ color: "#9097A1" }}>
      <Chevron direction={direction} />
    </IconButton>
  );
}

/** The project's forks, in the studio's order, each marked while open. */
function ForkList({ openId }: { openId: string | undefined }) {
  const forks = useForkList();
  if (forks.isError) return <Typography role="alert" sx={{ p: "7px 10px", fontSize: 13, color: "error.main" }}>{forks.error.message}</Typography>;
  if (!forks.data || forks.data.length === 0) return null;
  return (
    <>
      <Typography sx={{ ...sectionLabel, p: "10px 10px 6px" }}>Forks</Typography>
      <Box component="ul" aria-label="Forks" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: "2px" }}>
        {forks.data.map((fork) => (
          <ForkItem key={fork.fork_id} fork={fork} open={fork.fork_id === openId} />
        ))}
      </Box>
    </>
  );
}

function ForkItem({ fork, open }: { fork: ListedFork; open: boolean }) {
  const named = useMainPresentation()?.resultName?.(fork.origin.attempt_id);
  return (
    <Box component="li">
      <Link
        component={RouterLink}
        to={fork.link}
        aria-current={open ? "page" : undefined}
        underline="none"
        sx={{ p: "7px 10px", borderRadius: "7px", display: "flex", flexDirection: "column", bgcolor: open ? "#22262D" : "transparent", color: "text.primary" }}
      >
        <Typography noWrap sx={{ fontSize: 13, fontWeight: 600 }}>{fork.title}</Typography>
        <Typography noWrap sx={{ fontSize: 11.5, color: "text.secondary" }}>{named ? `From ${named}` : `From result ${fork.origin.attempt_id.slice(0, ORIGIN_ID_LENGTH)}`}</Typography>
      </Link>
    </Box>
  );
}

function Sidebar({
  project,
  location,
  forkId,
  integrationId,
  runId,
  open,
  onToggle,
}: {
  project: ProjectView;
  location: string | null;
  forkId: string | undefined;
  integrationId?: string;
  runId?: string;
  open: boolean;
  onToggle: () => void;
}) {
  const presentation = useMainPresentation();
  // The place where the conversation drafts the next version: Integration in the ordinary workspace, Main's own when one is presented.
  const workingLink = (
    <Link
      component={RouterLink}
      to="/integration"
      aria-current={location === "integration" ? "page" : undefined}
      underline="none"
      sx={{
        p: "7px 10px",
        borderRadius: "7px",
        bgcolor: location === "integration" ? "#22262D" : "transparent",
        color: "text.primary",
        fontSize: 13,
        fontWeight: 600,
      }}
    >
      {presentation?.workingLabel ?? "Integration"}
    </Link>
  );
  return (
    <Box
      component="nav"
      aria-label="Project sidebar"
      sx={{
        flex: `0 0 ${open ? 232 : COLLAPSED}px`,
        minWidth: 0,
        display: "flex",
        flexDirection: "column",
        bgcolor: "#131519",
        borderRight: "1px solid #23262C",
        overflow: "hidden",
      }}
    >
      {open && (
        <>
          <Box
            sx={{
              height: 48,
              display: "flex",
              alignItems: "center",
              px: "14px",
              flex: "none",
            }}
          >
            <Typography noWrap sx={{ fontSize: 14.5, fontWeight: 700 }}>
              {project.name}
            </Typography>
          </Box>
          <AllProjectsButton />
          <Box
            sx={{
              p: "6px 8px",
              display: "flex",
              flexDirection: "column",
              gap: "2px",
            }}
          >
            {!project.read_only && (
              <>
                {presentation === null && <Typography sx={{ ...sectionLabel, p: "0 10px 6px" }}>Integration</Typography>}
                {presentation === null && workingLink}
                <Typography sx={{ ...sectionLabel, p: presentation === null ? "10px 10px 6px" : "0 10px 6px" }}>Main</Typography>
                {presentation !== null && workingLink}
                {project.main.kind === "revisions" ? (
                  <Link
                    component={RouterLink}
                    to={`/main/revisions/${project.main.latest_revision}`}
                    aria-current={location === `${REVISION_PREFIX}${project.main.latest_revision}` ? "page" : undefined}
                    underline="none"
                    sx={{
                      p: "7px 10px",
                      borderRadius: "7px",
                      bgcolor: location === `${REVISION_PREFIX}${project.main.latest_revision}` ? "#22262D" : "transparent",
                      color: "text.primary",
                      fontSize: 13,
                      fontWeight: 600,
                    }}
                  >
                    {mainWords(project.main)}
                  </Link>
                ) : (
                  <Typography
                    role={project.main.kind === "unreadable" ? "alert" : undefined}
                    sx={{ p: "7px 10px", fontSize: 13, color: project.main.kind === "unreadable" ? "error.main" : "text.secondary" }}
                  >
                    {mainWords(project.main)}
                  </Typography>
                )}
              </>
            )}
            {!project.read_only && <ForkList openId={forkId} />}
            {!project.read_only && presentation?.integrations && <presentation.integrations.List openId={integrationId} />}
            <RunList openRunId={runId} />
          </Box>
        </>
      )}
      <Box
        sx={{
          mt: "auto",
          height: 48,
          flex: "none",
          display: "flex",
          alignItems: "center",
          justifyContent: open ? "flex-end" : "center",
          px: open ? "10px" : 0,
          borderTop: "1px solid #23262C",
        }}
      >
        <PanelToggle label={open ? "Collapse sidebar" : "Expand sidebar"} expanded={open} direction={open ? "left" : "right"} onToggle={onToggle} />
      </Box>
    </Box>
  );
}

/** Tells the studio which location the operator is viewing, so it can bring them back to it. */
function useReportLocation(location: string | null) {
  const api = useApi();
  const report = useMutation({
    mutationFn: async (viewed: string) => {
      const { error } = await api.PUT("/api/project/location", { body: { location: viewed } });
      if (error) throw new Error(failureMessage(error, "The studio did not accept the location."));
    },
  });
  const { mutate } = report;
  useEffect(() => {
    if (location) mutate(location);
  }, [location, mutate]);
  return report;
}

function Main({
  project,
  location,
  forkId,
  integrationId,
  browse,
  selected,
  onSelect,
}: {
  project: ProjectView;
  location: string | null;
  forkId: string | undefined;
  integrationId: string | undefined;
  browse: RunSelection | undefined;
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const resultId = location?.startsWith(RESULT_PREFIX) ? location.slice(RESULT_PREFIX.length) : null;
  // A result is a place only once its attempt reads; a link naming no attempt is explained, not recorded.
  const attempt = useAttempt(resultId);
  const revisionNumber = location?.startsWith(REVISION_PREFIX) ? location.slice(REVISION_PREFIX.length) : null;
  const revision = useRevision(revisionNumber);
  const readable = resultId !== null ? attempt.isSuccess : revisionNumber !== null ? revision.isSuccess : true;
  const report = useReportLocation(readable ? location : null);
  // A browse address is read-only and is no studio location: nothing reports it, and it has no conversation or approval.
  const integration = browse === undefined && resultId === null && revisionNumber === null;
  const presentation = useMainPresentation();
  if (forkId !== undefined) {
    return (
      <>
        {report.isError && (
          <Alert severity="error" sx={{ m: 2 }}>
            {report.error.message}
          </Alert>
        )}
        <ForkMain forkId={forkId} projectName={project.name} />
      </>
    );
  }
  const integrations = presentation?.integrations;
  if (integrationId !== undefined && integrations) {
    return (
      <Box component="main" sx={{ flex: "1 1 560px", minWidth: 0, display: "flex", flexDirection: "column", bgcolor: "#16181C" }}>
        <Box sx={{ flex: "none", minHeight: 56, px: 3, py: "10px", display: "flex", alignItems: "center", gap: "12px", borderBottom: "1px solid #23262C" }}>
          <Typography component="h1" noWrap sx={{ fontSize: 19, fontWeight: 650, letterSpacing: "-.01em" }}>
            {integrations.title(integrationId)}
          </Typography>
        </Box>
        {report.isError && (
          <Alert severity="error" sx={{ m: 2 }}>
            {report.error.message}
          </Alert>
        )}
        <Box sx={{ flex: 1, minHeight: 0, overflow: "auto" }}>
          <integrations.Body integrationId={integrationId} />
        </Box>
      </Box>
    );
  }
  if (!location && browse === undefined) {
    return (
      <Box component="main" sx={{ flex: "1 1 560px", minWidth: 0, p: 3, bgcolor: "#16181C" }}>
        <Typography component="h1" sx={{ fontSize: 19, fontWeight: 650, mb: 1 }}>
          {project.name}
        </Typography>
        <Typography sx={{ mb: 1 }}>This project has no location at this address.</Typography>
        <Link component={RouterLink} to="/integration">
          {presentation?.name ?? "Integration"}
        </Link>
      </Box>
    );
  }
  return (
    <Box
      component="main"
      sx={{
        flex: "1 1 560px",
        minWidth: 0,
        display: "flex",
        flexDirection: "column",
        bgcolor: "#16181C",
      }}
    >
      <Box
        sx={{
          flex: "none",
          minHeight: 56,
          px: 3,
          py: "10px",
          display: "flex",
          alignItems: "center",
          gap: "12px",
          borderBottom: "1px solid #23262C",
        }}
      >
        <Typography component="h1" noWrap sx={{ fontSize: 19, fontWeight: 650, letterSpacing: "-.01em" }}>
          {project.name}
        </Typography>
        {browse === undefined && (
        <Chip
          label={mainWords(project.main)}
          size="small"
          sx={{
            height: 22,
            fontSize: 11.5,
            fontWeight: 500,
            bgcolor: "rgba(107,214,168,.14)",
            color: "success.main",
            border: "1px solid rgba(107,214,168,.35)",
          }}
        />
        )}
      </Box>
      {integration && <ApprovalPanel displayed={selected} />}
      {report.isError && (
        <Alert severity="error" sx={{ m: 2 }}>
          {report.error.message}
        </Alert>
      )}
      <Box sx={{ flex: 1, minHeight: 0, overflow: "auto" }}>
        {browse !== undefined ? (
          <RunsBody selection={browse} />
        ) : revisionNumber !== null ? (
          <RevisionPanel revision={revision} />
        ) : resultId === null ? (
          presentation !== null ? (
            <presentation.Workbench />
          ) : (
            <>
              <References />
              <Proposal selected={selected} onSelect={onSelect} />
            </>
          )
        ) : (
          <ResultView />
        )}
      </Box>
    </Box>
  );
}

function Conversation({
  open,
  onToggle,
  onOpenVersion,
  forkId,
  integrationId,
  title,
}: {
  open: boolean;
  onToggle: () => void;
  onOpenVersion: (id: string) => void;
  forkId: string | undefined;
  integrationId?: string;
  title: string;
}) {
  const Notes = useMainPresentation()?.integrations?.Notes;
  return (
    <Box
      component="aside"
      aria-label="Conversation"
      sx={{
        flex: `0 0 ${open ? 360 : COLLAPSED}px`,
        minWidth: 0,
        display: "flex",
        flexDirection: "column",
        bgcolor: "#131519",
        borderLeft: "1px solid #23262C",
        overflow: "hidden",
      }}
    >
      <Box
        sx={{
          flex: "none",
          height: 48,
          px: open ? 2 : 0,
          display: "flex",
          alignItems: "center",
          justifyContent: open ? "space-between" : "center",
          borderBottom: "1px solid #23262C",
        }}
      >
        {open && (
          <Typography component="h2" sx={{ fontWeight: 600, fontSize: 13.5 }}>
            {title}
          </Typography>
        )}
        <PanelToggle label={open ? "Hide conversation" : "Show conversation"} expanded={open} direction={open ? "right" : "left"} onToggle={onToggle} />
      </Box>
      {open && (integrationId !== undefined && Notes ? <Notes integrationId={integrationId} /> : <ConversationThread onOpenVersion={onOpenVersion} forkId={forkId} />)}
    </Box>
  );
}
