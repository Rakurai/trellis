import { Experiments } from "./Experiments";
import { Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, SvgIcon, TextField, Typography } from "@mui/material";
import { type ReactNode, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Chooser } from "./Chooser";
import { Conversation } from "./Conversation";
import { DraftEditor } from "./DraftEditor";
import { EvidenceCard } from "./EvidenceCard";
import type { Change, StudioProps, Tab } from "./studio";
import { TabSidebar } from "./TabSidebar";
import { quiet, viewportHeight } from "./theme";
import { Workspaces } from "./Workspaces";

const COLLAPSED = 48;

/** Where a tab is looking: a stack of focused changes (null is the tab's own lineage) with the position in it. */
type Browse = { stack: (string | null)[]; at: number };
const START: Browse = { stack: [null], at: 0 };

const errorText = (error: unknown) => {
  const fields = (error as { fields?: { field: string; message: string }[] } | null)?.fields ?? [];
  const head = error instanceof Error ? error.message : "The studio could not do that.";
  return fields.length > 0 ? `${head} ${fields.map((entry) => `${entry.field}: ${entry.message}`).join("; ")}` : head;
};

/** The change and its parents back to the root, newest first. */
function chain(from: string | null | undefined, byId: Map<string, Change>): Change[] {
  const out: Change[] = [];
  const seen = new Set<string>();
  let id = from ?? null;
  while (id && !seen.has(id)) {
    seen.add(id);
    const change = byId.get(id);
    if (!change) break;
    out.push(change);
    id = change.parent;
  }
  return out;
}

/** The Round 2 laptop layout: tabs and project browsing on the left, the active lineage in the middle, its conversation on the right. */
export function Workspace(props: StudioProps) {
  const { state } = props;
  if (!state.project) return <Chooser {...props} />;
  return <Open {...props} />;
}

function Open({ state, act, busy }: StudioProps) {
  const tab: Tab | null = state.tabs.find((listed) => listed.id === state.active) ?? state.tabs[0] ?? null;
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [conversationOpen, setConversationOpen] = useState(true);
  const [showWorkspaces, setShowWorkspaces] = useState(false);
  const [importing, setImporting] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [browsing, setBrowsing] = useState<Record<string, Browse>>({});
  const scrolls = useRef(new Map<string, number>());
  const scroller = useRef<HTMLDivElement | null>(null);
  const opened = useRef<string | null>(null);

  const byId = useMemo(() => new Map(state.changes.map((change) => [change.id, change])), [state.changes]);
  const browse = (tab && browsing[tab.id]) || START;
  const focus = browse.stack[browse.at] ?? null;
  const focused = focus ? byId.get(focus) : undefined;

  // An empty project needs somewhere to import into. Opening a tab commissions nothing.
  const projectPath: string = state.project?.path ?? "";
  useEffect(() => {
    if (state.tabs.length === 0 && opened.current !== projectPath) {
      opened.current = projectPath;
      void act("open", { tip: null }).catch((error: unknown) => setProblem(errorText(error)));
    }
  }, [state.tabs.length, projectPath, act]);

  const lineage = useMemo(() => {
    if (focused) return chain(focused.id, byId);
    if (!tab) return [];
    const tip = chain(tab.tip, byId);
    const inTip = new Set(tip.map((change) => change.id));
    const extras: Change[] = [];
    for (const id of [tab.pending, tab.failed]) {
      const change = typeof id === "string" ? byId.get(id) : undefined;
      if (change && !inTip.has(change.id) && !extras.includes(change)) extras.push(change);
    }
    return [...extras, ...tip];
  }, [focused, tab, byId]);
  const inTab = useMemo(() => new Set(lineage.map((change) => change.id)), [lineage]);
  const waiting = !focused && typeof tab?.pending === "string" && !byId.has(tab.pending);

  const move = (update: (current: Browse) => Browse) => {
    if (!tab) return;
    setBrowsing((all) => ({ ...all, [tab.id]: update(all[tab.id] ?? START) }));
  };
  const open = (id: string) => move((current) => (current.stack[current.at] === id ? current : { stack: [...current.stack.slice(0, current.at + 1), id], at: current.at + 1 }));
  const home = () => move((current) => (current.stack[current.at] === null ? current : { stack: [...current.stack.slice(0, current.at + 1), null], at: current.at + 1 }));
  const back = () => move((current) => ({ ...current, at: Math.max(0, current.at - 1) }));
  const forward = () => move((current) => ({ ...current, at: Math.min(current.stack.length - 1, current.at + 1) }));

  // Each tab and view keeps its own reading position across polling and switching.
  const scrollKey = `${tab?.id ?? ""}:${focus ?? ""}`;
  useLayoutEffect(() => {
    if (scroller.current) scroller.current.scrollTop = scrolls.current.get(scrollKey) ?? 0;
  }, [scrollKey]);

  const attempt = useCallback(
    async (action: string, args?: Record<string, unknown>) => {
      setProblem(null);
      try {
        await act(action, args);
      } catch (error) {
        setProblem(errorText(error));
      }
    },
    [act],
  );

  const tool = useCallback(async (action:string,args?:Record<string,unknown>)=>{
    await act(action,args);
    if (action==="workspace") setShowWorkspaces(true);
    if (action==="prepare") setShowWorkspaces(false);
    if (["workspace","prepare","draft","submit"].includes(action)) scroller.current?.scrollTo({top:0});
  },[act]);
  const draftOpen = !!tab?.draft;
  const canDraft = !!tab && !tab.pending && !draftOpen && !tab.replying && !busy;

  return (
    <Box sx={{ height: viewportHeight, display: "flex", overflow: "hidden", bgcolor: "#101114" }}>
      <Side
        label="Project sidebar"
        component="nav"
        open={sidebarOpen}
        toggle={{ label: sidebarOpen ? "Collapse sidebar" : "Expand sidebar", onClick: () => setSidebarOpen(!sidebarOpen) }}
        edge="left"
        width={272}
        headerHeight={48}
        title={
          <Typography noWrap sx={{ fontSize: 14.5, fontWeight: 700 }}>
            {state.project?.name}
          </Typography>
        }
      >
        <TabSidebar state={state} act={act} busy={busy} tab={tab} focus={focus} inTab={inTab} onBrowse={open} />
      </Side>

      <Box component="main" sx={{ flex: "1 1 560px", minWidth: 0, display: "flex", flexDirection: "column", bgcolor: "#16181C" }}>
        <Box sx={{ flex: "none", minHeight: 56, px: 3, py: "10px", display: "flex", alignItems: "center", gap: "10px", flexWrap: "wrap", borderBottom: "1px solid #23262C" }}>
          <Button size="small" onClick={()=>void act("close_project")}>Projects</Button>
          <Arrow label="Back" disabled={browse.at === 0} onClick={back} path="M15.41 7.41 14 6l-6 6 6 6 1.41-1.41L10.83 12z" />
          <Arrow label="Forward" disabled={browse.at >= browse.stack.length - 1} onClick={forward} path="M8.59 16.59 10 18l6-6-6-6-1.41 1.41L13.17 12z" />
          <Typography component="h1" noWrap sx={{ fontSize: 19, fontWeight: 650, letterSpacing: "-.01em", flex: 1, minWidth: 120 }}>
            {tab?.title || state.project?.name}
          </Typography>
          {focus && (
            <Button size="small" onClick={home} sx={{ textTransform: "none" }}>
              Back to tab lineage
            </Button>
          )}
          <Button size="small" variant="outlined" disabled={!tab || draftOpen || busy} onClick={() => setImporting(true)} sx={{ textTransform: "none" }}>
            Import
          </Button>
          <Button size="small" variant="contained" disabled={!canDraft} onClick={() => tab && void attempt("draft", { tab: tab.id, kind: "instruction" })} sx={{ textTransform: "none" }}>
            New change
          </Button>
          <Button size="small" variant="outlined" disabled={!canDraft} onClick={() => tab && void attempt("draft", { tab: tab.id, kind: "edits" })} sx={{ textTransform: "none" }}>
            Exact edit
          </Button>
          <Button size="small" aria-pressed={showWorkspaces} onClick={() => setShowWorkspaces(!showWorkspaces)} sx={{ textTransform: "none" }}>
            {`Workspaces · ${state.workspaces.length}`}
          </Button>
        </Box>

        {problem && (
          <Alert severity="error" onClose={() => setProblem(null)} sx={{ m: 2, mb: 0 }}>
            {problem}
          </Alert>
        )}
        {state.errors.map((error) => (
          <Alert key={error} severity="warning" sx={{ m: 2, mb: 0 }}>
            {error}
          </Alert>
        ))}

        <Box
          ref={scroller}
          onScroll={(event) => scrolls.current.set(scrollKey, event.currentTarget.scrollTop)}
          sx={{ flex: 1, minHeight: 0, overflow: "auto", p: 2, display: "flex", flexDirection: "column", gap: 2 }}
        >
          {showWorkspaces && <Workspaces state={state} act={tool} busy={busy} />}
          {tab && <Experiments key={tab.id+"-search"} state={state} act={act} busy={busy} tab={tab} />}
          {tab && draftOpen && <DraftEditor key={tab.id} state={state} act={tool} busy={busy} tab={tab} />}
          {focus && !focused && <Alert severity="info">That change is no longer listed.</Alert>}
          {focused && (
            <Typography sx={quiet}>Browsing from {focused.id}. This view is separate from the tab's own lineage.</Typography>
          )}
          {waiting && <Typography sx={quiet}>Accepted work is starting…</Typography>}
          {tab &&
            lineage.map((change) => (
              <EvidenceCard key={change.id} state={state} act={tool} busy={busy} change={change} tab={tab} />
            ))}
          {tab && lineage.length === 0 && !waiting && !draftOpen && (
            <Box sx={{ p: 4, textAlign: "center" }}>
              <Typography sx={{ fontSize: 15, fontWeight: 600, mb: 0.5 }}>This tab has no changes yet</Typography>
              <Typography sx={quiet}>Import a workflow, describe a change, or pick one from the project list.</Typography>
            </Box>
          )}
          {!tab && <Typography sx={quiet}>Open a tab to begin.</Typography>}
        </Box>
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
            {tab?.title || "Conversation"}
          </Typography>
        }
      >
        {tab ? <Conversation key={tab.id} state={state} act={act} busy={busy} tab={tab} /> : null}
      </Side>

      {importing && tab && <ImportDialog tab={tab} act={act} onClose={() => setImporting(false)} />}
    </Box>
  );
}

function Arrow({ label, disabled, onClick, path }: { label: string; disabled: boolean; onClick: () => void; path: string }) {
  return (
    <IconButton aria-label={label} size="small" disabled={disabled} onClick={onClick} sx={{ color: "#9097A1" }}>
      <SvgIcon fontSize="small">
        <path d={path} />
      </SvgIcon>
    </IconButton>
  );
}

/** Import an existing workflow by its path or by uploading it. Nothing starts until the draft is approved. */
function ImportDialog({ tab, act, onClose }: Pick<StudioProps, "act"> & { tab: Tab; onClose: () => void }) {
  const [path, setPath] = useState("");
  const [working, setWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const prepare = async (file: string) => {
    setWorking(true);
    setError(null);
    try {
      await act("prepare", { tab: tab.id, path: file });
      onClose();
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setWorking(false);
    }
  };

  const upload = async (file: File) => {
    setWorking(true);
    setError(null);
    try {
      const body = new FormData();
      body.append("file", file);
      const response = await fetch("/api/upload", { method: "POST", body });
      if (!response.ok) throw new Error(`The upload failed (${response.status}).`);
      const stored = (await response.json()) as { path: string };
      await prepare(stored.path);
    } catch (failure) {
      setError(errorText(failure));
      setWorking(false);
    }
  };

  return (
    <Dialog open onClose={working ? undefined : onClose} fullWidth maxWidth="sm">
      <DialogTitle>Import a workflow</DialogTitle>
      <DialogContent sx={{ display: "flex", flexDirection: "column", gap: 2, pt: "8px !important" }}>
        <Typography sx={quiet}>Prepares a draft for review. Nothing runs until you approve it.</Typography>
        <TextField label="Workflow path" value={path} onChange={(event) => setPath(event.target.value)} disabled={working} size="small" fullWidth slotProps={{ htmlInput: { spellCheck: false } }} />
        <Button component="label" variant="outlined" disabled={working} sx={{ alignSelf: "flex-start", textTransform: "none" }}>
          Upload a file instead
          <input
            hidden
            type="file"
            accept=".json,application/json"
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = "";
              if (file) void upload(file);
            }}
          />
        </Button>
        {error && <Alert severity="error">{error}</Alert>}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={working}>
          Cancel
        </Button>
        <Button variant="contained" disabled={working || path.trim() === ""} onClick={() => void prepare(path.trim())}>
          Prepare import
        </Button>
      </DialogActions>
    </Dialog>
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
      {/* Hidden rather than unmounted so a conversation and its unsent text survive collapsing. */}
      <Box sx={{ flex: 1, minHeight: 0, display: open ? "flex" : "none", flexDirection: "column", overflow: "auto" }}>{children}</Box>
    </Box>
  );
}
