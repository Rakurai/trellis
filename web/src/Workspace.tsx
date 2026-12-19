import { Alert, Box, Chip, IconButton, Link, SvgIcon, Typography } from "@mui/material";
import { type ReactNode, useState } from "react";
import { Link as RouterLink, useParams } from "react-router-dom";
import { Cards } from "./Cards";
import { Conversation } from "./Conversation";
import { useProjectEvents } from "./projectEvents";
import { type BranchList, MAIN, type StudioView, useBranches } from "./queries";
import { quiet, sectionLabel, viewportHeight } from "./theme";

const COLLAPSED = 48;

type Project = NonNullable<StudioView["project"]>;

/** The Round 2 laptop layout: branches on the left, the branch's cards in the middle, its conversation on the right. */
export function Workspace({ project, missingSettings }: { project: Project; missingSettings: string[] }) {
  const branch = useParams()["*"] || MAIN;
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [conversationOpen, setConversationOpen] = useState(true);
  useProjectEvents();
  return (
    <Box sx={{ height: viewportHeight, display: "flex", overflow: "hidden", bgcolor: "#101114" }}>
      <Side
        label="Project sidebar"
        component="nav"
        open={sidebarOpen}
        toggle={{ label: sidebarOpen ? "Collapse sidebar" : "Expand sidebar", onClick: () => setSidebarOpen(!sidebarOpen) }}
        edge="left"
        width={232}
      >
        <Typography noWrap sx={{ height: 48, display: "flex", alignItems: "center", px: "14px", flex: "none", fontSize: 14.5, fontWeight: 700 }}>
          {project.name}
        </Typography>
        <BranchLinks open={branch} />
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
          <Chip label={branch === MAIN ? "Main" : branch} size="small" sx={{ height: 22, fontSize: 11.5, bgcolor: "rgba(107,214,168,.14)", color: "success.main", border: "1px solid rgba(107,214,168,.35)" }} />
        </Box>
        <Cards key={branch} branch={branch} />
      </Box>
      <Side
        label="Conversation"
        component="aside"
        open={conversationOpen}
        toggle={{ label: conversationOpen ? "Hide conversation" : "Show conversation", onClick: () => setConversationOpen(!conversationOpen) }}
        edge="right"
        width={360}
      >
        <Typography component="h2" sx={{ height: 56, px: 2, display: "flex", alignItems: "center", flex: "none", fontWeight: 600, fontSize: 13.5, borderBottom: "1px solid #23262C" }}>
          {branch === MAIN ? "Main" : branch}
        </Typography>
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
  children,
}: {
  label: string;
  component: "nav" | "aside";
  open: boolean;
  toggle: { label: string; onClick: () => void };
  edge: "left" | "right";
  width: number;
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
      {open && <Box sx={{ flex: 1, minHeight: 0, display: "flex", flexDirection: "column", overflow: "auto" }}>{children}</Box>}
      <Box sx={{ mt: open ? 0 : "auto", height: 48, flex: "none", display: "flex", alignItems: "center", justifyContent: open && edge === "left" ? "flex-end" : open ? "flex-start" : "center", px: open ? "10px" : 0, borderTop: "1px solid #23262C" }}>
        <IconButton aria-label={toggle.label} aria-expanded={open} onClick={toggle.onClick} size="small" sx={{ color: "#9097A1" }}>
          <SvgIcon fontSize="small">
            <path d={pointsLeft ? "M15.41 7.41 14 6l-6 6 6 6 1.41-1.41L10.83 12z" : "M8.59 16.59 10 18l6-6-6-6-1.41 1.41L13.17 12z"} />
          </SvgIcon>
        </IconButton>
      </Box>
    </Box>
  );
}

/** Main first, then the other branches as the studio lists them; the branch holding the run is marked in words. */
function BranchLinks({ open }: { open: string }) {
  const branches = useBranches();
  if (branches.isError) return <Alert severity="error" sx={{ m: 1 }}>{branches.error.message}</Alert>;
  const listed: BranchList["branches"] = branches.data?.branches ?? [];
  const ordered = [...listed.filter((branch) => branch.main), ...listed.filter((branch) => !branch.main)];
  return (
    <Box sx={{ p: "6px 8px", display: "flex", flexDirection: "column", gap: "2px" }}>
      <Typography sx={{ ...sectionLabel, p: "0 10px 6px" }}>Branches</Typography>
      <Box component="ul" aria-label="Branches" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: "2px" }}>
        {ordered.map((branch) => (
          <Box component="li" key={branch.name}>
            <Link
              component={RouterLink}
              to={`/branch/${branch.name}`}
              aria-current={branch.name === open ? "page" : undefined}
              underline="none"
              sx={{ p: "7px 10px", borderRadius: "7px", display: "flex", alignItems: "center", gap: 1, bgcolor: branch.name === open ? "#22262D" : "transparent", color: "text.primary", fontSize: 13, fontWeight: 600 }}
            >
              <Box component="span" sx={{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis" }}>
                {branch.main ? "Main" : branch.name}
              </Box>
              {branch.running && (
                <Typography component="span" sx={{ ...quiet, fontSize: 11.5, color: "warning.main", display: "flex", alignItems: "center", gap: "5px" }}>
                  <Box component="span" aria-hidden sx={{ width: 7, height: 7, borderRadius: "50%", bgcolor: "warning.main" }} />
                  Running
                </Typography>
              )}
            </Link>
          </Box>
        ))}
      </Box>
    </Box>
  );
}
