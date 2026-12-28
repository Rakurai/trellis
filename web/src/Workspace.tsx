import { Alert, Box, Chip, IconButton, SvgIcon, Typography } from "@mui/material";
import { type ReactNode, useState } from "react";
import { Navigate, useParams } from "react-router-dom";
import { Branches } from "./Branches";
import { Cards } from "./Cards";
import { Conversation } from "./Conversation";
import { IntegrationBar } from "./IntegrationBar";
import { useProjectEvents } from "./projectEvents";
import { type StudioView, useBranches } from "./queries";
import { viewportHeight } from "./theme";

const COLLAPSED = 48;

type Project = NonNullable<StudioView["project"]>;

/** The Round 2 laptop layout: branches on the left, the branch's cards in the middle, its conversation on the right. */
export function Workspace({ project, missingSettings }: { project: Project; missingSettings: string[] }) {
  const branch = useParams()["*"] ?? "";
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [conversationOpen, setConversationOpen] = useState(true);
  useProjectEvents();
  const branches = useBranches();
  const view = branches.isError ? undefined : branches.data?.branches.find((listed) => listed.name === branch);
  // A branch that is gone (approved, or never there) leaves nothing to show; the default branch Optimus names is always there.
  if (!branches.isError && branches.data && !branches.isFetching && !view) return <Navigate to={`/branch/${branches.data.default_branch}`} replace />;
  if (!branch) return branches.isError ? <Alert severity="error">{branches.error.message}</Alert> : null;
  return (
    <Box sx={{ height: viewportHeight, display: "flex", overflow: "hidden", bgcolor: "#101114" }}>
      <Side
        label="Project sidebar"
        component="nav"
        open={sidebarOpen}
        toggle={{ label: sidebarOpen ? "Collapse sidebar" : "Expand sidebar", onClick: () => setSidebarOpen(!sidebarOpen) }}
        edge="left"
        width={232}
        headerHeight={48}
        title={
          <Typography noWrap sx={{ fontSize: 14.5, fontWeight: 700 }}>
            {project.name}
          </Typography>
        }
      >
        <Branches open={branch} />
        {missingSettings.length > 0 && (
          <Alert severity="warning" sx={{ m: 1, fontSize: 12.5 }}>
            {`Missing settings: ${missingSettings.join(", ")}. The agent cannot reply until they are set.`}
          </Alert>
        )}
      </Side>
      <Box component="main" sx={{ flex: "1 1 560px", minWidth: 0, display: "flex", flexDirection: "column", bgcolor: "#16181C" }}>
        <Box sx={{ flex: "none", minHeight: 56, px: 3, py: "10px", display: "flex", alignItems: "center", gap: "12px", borderBottom: "1px solid #23262C" }}>
          <Typography component="h1" noWrap sx={{ fontSize: 19, fontWeight: 650, letterSpacing: "-.01em" }}>
            {project.name}
          </Typography>
          <Chip label={branch} size="small" sx={{ height: 22, fontSize: 11.5, bgcolor: "rgba(107,214,168,.14)", color: "success.main", border: "1px solid rgba(107,214,168,.35)" }} />
        </Box>
        {view?.integrates && <IntegrationBar key={branch} branch={branch} source={view.integrates} approvable={view.approvable} approveFailure={view.approve_failure ?? null} />}
        <Cards key={branch} branch={branch} />
      </Box>
      <Side
        label="Conversation"
        component="aside"
        open={conversationOpen}
        toggle={{ label: conversationOpen ? "Hide conversation" : "Show conversation", onClick: () => setConversationOpen(!conversationOpen) }}
        edge="right"
        width={360}
        headerHeight={56}
        title={
          <Typography component="h2" noWrap sx={{ fontWeight: 600, fontSize: 13.5 }}>
            {branch}
          </Typography>
        }
      >
        <Conversation key={branch} branch={branch} />
      </Side>
    </Box>
  );
}

/** A collapsible column. Its toggle stays visible when the content is hidden. */
function Side({
  label,
  component,
  open,
  toggle,
  edge,
  width,
  headerHeight,
  title,
  children,
}: {
  label: string;
  component: "nav" | "aside";
  open: boolean;
  toggle: { label: string; onClick: () => void };
  edge: "left" | "right";
  width: number;
  headerHeight: number;
  title: ReactNode;
  children: ReactNode;
}) {
  const pointsLeft = open === (edge === "left");
  return (
    <Box
      component={component}
      aria-label={label}
      sx={{
        flex: `0 0 ${open ? width : COLLAPSED}px`,
        minWidth: 0,
        display: "flex",
        flexDirection: "column",
        bgcolor: "#131519",
        [edge === "left" ? "borderRight" : "borderLeft"]: "1px solid #23262C",
        overflow: "hidden",
      }}
    >
      <Box
        sx={{
          height: headerHeight,
          flex: "none",
          display: "flex",
          flexDirection: edge === "left" ? "row" : "row-reverse",
          alignItems: "center",
          justifyContent: open ? "space-between" : "center",
          gap: 1,
          px: open ? "10px" : 0,
          borderBottom: "1px solid #23262C",
        }}
      >
        {open && <Box sx={{ minWidth: 0, flex: 1, px: edge === "left" ? "4px" : 0 }}>{title}</Box>}
        <IconButton aria-label={toggle.label} aria-expanded={open} onClick={toggle.onClick} size="small" sx={{ color: "#9097A1" }}>
          <SvgIcon fontSize="small">
            <path d={pointsLeft ? "M15.41 7.41 14 6l-6 6 6 6 1.41-1.41L10.83 12z" : "M8.59 16.59 10 18l6-6-6-6-1.41 1.41L13.17 12z"} />
          </SvgIcon>
        </IconButton>
      </Box>
      {open && <Box sx={{ flex: 1, minHeight: 0, display: "flex", flexDirection: "column", overflow: "auto" }}>{children}</Box>}
    </Box>
  );
}
