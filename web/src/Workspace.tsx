import { Alert, Box, Chip, Link, Typography } from "@mui/material";
import { useQuery } from "@tanstack/react-query";
import { Link as RouterLink } from "react-router-dom";
import { useApi } from "./api/ApiContext";
import type { ProjectView } from "./studio";

const sectionLabel = {
  fontSize: 11,
  fontWeight: 600,
  letterSpacing: ".07em",
  textTransform: "uppercase",
  color: "#9097A1",
} as const;

/** The Round 2 laptop layout: project sidebar, workspace and conversation side by side. */
export function Workspace({ project }: { project: ProjectView }) {
  return (
    <Box sx={{ height: "100vh", display: "flex", overflow: "hidden", bgcolor: "#101114" }}>
      <Sidebar project={project} />
      <Main project={project} />
      <Conversation />
    </Box>
  );
}

function Sidebar({ project }: { project: ProjectView }) {
  return (
    <Box
      component="nav"
      aria-label="Project sidebar"
      sx={{ flex: "0 0 232px", minWidth: 0, display: "flex", flexDirection: "column", bgcolor: "#131519", borderRight: "1px solid #23262C", overflow: "hidden" }}
    >
      <Box sx={{ height: 48, display: "flex", alignItems: "center", px: "14px", flex: "none" }}>
        <Typography noWrap sx={{ fontSize: 14.5, fontWeight: 700 }}>
          {project.name}
        </Typography>
      </Box>
      <Box sx={{ p: "6px 8px", display: "flex", flexDirection: "column", gap: "2px" }}>
        <Typography sx={{ ...sectionLabel, p: "0 10px 6px" }}>Integration</Typography>
        <Link
          component={RouterLink}
          to="/"
          aria-current="page"
          underline="none"
          sx={{ p: "7px 10px", borderRadius: "7px", bgcolor: "#22262D", color: "text.primary", fontSize: 13, fontWeight: 600 }}
        >
          Integration
        </Link>
      </Box>
    </Box>
  );
}

function Main({ project }: { project: ProjectView }) {
  return (
    <Box component="main" sx={{ flex: "1 1 560px", minWidth: 0, display: "flex", flexDirection: "column", bgcolor: "#16181C" }}>
      <Box sx={{ flex: "none", minHeight: 56, px: 3, py: "10px", display: "flex", alignItems: "center", gap: "12px", borderBottom: "1px solid #23262C" }}>
        <Typography component="h1" noWrap sx={{ fontSize: 19, fontWeight: 650, letterSpacing: "-.01em" }}>
          {project.name}
        </Typography>
        <Chip
          label="Main · empty"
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
      </Box>
    </Box>
  );
}

function Conversation() {
  const api = useApi();
  const thread = useQuery({
    queryKey: ["conversation", "integration"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/project/conversations/integration");
      if (error || !data) throw new Error(error?.error.message ?? "The conversation did not load.");
      return data;
    },
  });

  return (
    <Box
      component="aside"
      aria-label="Conversation"
      sx={{ flex: "0 0 360px", minWidth: 0, display: "flex", flexDirection: "column", bgcolor: "#131519", borderLeft: "1px solid #23262C", overflow: "hidden" }}
    >
      <Box sx={{ flex: "none", height: 48, px: 2, display: "flex", alignItems: "center", borderBottom: "1px solid #23262C" }}>
        <Typography component="h2" sx={{ fontWeight: 600, fontSize: 13.5 }}>
          Integration
        </Typography>
      </Box>
      <Box sx={{ flex: 1, minHeight: 0, overflow: "hidden", p: 2, display: "flex", flexDirection: "column", justifyContent: "flex-end", gap: 1 }}>
        {thread.isError && <Alert severity="error">{thread.error.message}</Alert>}
        {thread.data?.messages.length === 0 && (
          <Typography sx={{ fontSize: 12, color: "#9097A1" }}>No messages yet</Typography>
        )}
        {thread.data?.messages.map((message) => (
          <Typography key={message.id} sx={{ fontSize: 13 }}>
            {message.text}
          </Typography>
        ))}
      </Box>
    </Box>
  );
}
