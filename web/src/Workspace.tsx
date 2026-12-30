import ChevronLeft from "@mui/icons-material/ChevronLeft";
import ChevronRight from "@mui/icons-material/ChevronRight";
import KeyboardArrowDown from "@mui/icons-material/KeyboardArrowDown";
import { upload as storeFile, type Act } from "./studio";
import { ExplorationCard, Experiments } from "./Experiments";
import {
  Alert,
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Drawer,
  useMediaQuery,
  IconButton,
  LinearProgress,
  TextField,
  Typography,
} from "@mui/material";
import { type ReactNode, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Chooser, ProjectDefaults } from "./Chooser";
import { PictureDrawer, PictureProvider } from "./Pictures";
import { Conversation } from "./Conversation";
import { DraftEditor } from "./DraftEditor";
import { EvidenceCard } from "./EvidenceCard";
import type { Change, Schema, StudioProps, Tab } from "./studio";
import { ActivityPanel } from "./ActivityPanel";
import { TabSidebar, changeLabel, draftBasis } from "./TabSidebar";
import { panel, quiet } from "./theme";
import { Workspaces } from "./Workspaces";

const REGIONS: Record<string, string> = {
  Digit1: "region-branches",
  Digit2: "region-timeline",
  Digit3: "region-studio",
  Digit4: "region-activity",
};
/** Everything that leaves the branch or the draft first settles pending saves. */
const SETTLES = [
  "workspace",
  "fork_draft",
  "lock_sample",
  "add_evaluations",
  "select",
  "open",
  "close_project",
  "draft",
  "prepare",
  "send",
  "undo_edit",
  "archive",
  "restore",
  "rename",
  "adopt",
  "dismiss",
  "explore",
];
const focusRing = {
  "&:focus-visible": { outline: "2px solid", outlineColor: "primary.main", outlineOffset: "-2px" },
} as const;

const errorText = (error: unknown) => (error instanceof Error ? error.message : "The Studio could not do that.");
type Entry = NonNullable<Tab["entries"]>[number];
const isChange = (entry: Entry): entry is Schema["BranchChange"] => "change" in entry;

/** The Round 2 laptop layout: branches on the left, the selected branch's own timeline in the middle, its conversation on the right. */
type LoadingProps = Omit<StudioProps, "state"> & { state?: StudioProps["state"]; scope?: string | null };
export function Workspace({ state, scope, ...props }: LoadingProps) {
  // Either channel can observe a switch first. Hide the old side until it catches up.
  const evidence = state ? (state.project?.activity_scope ?? null) : undefined;
  const [matched, setMatched] = useState<string | null>();
  if (evidence !== undefined && evidence === scope && matched !== scope) setMatched(scope);
  const project = scope === undefined || (scope === matched && evidence !== undefined) ? evidence : scope;
  if (state && !state.project && !project) return <Chooser {...props} state={state} />;
  const current = state?.project && evidence === project ? state : undefined;
  return <Open key={project ?? state?.project?.path} {...props} state={current} scope={project} />;
}

function Open({ state, act, busy, saveDraft, scope }: LoadingProps) {
  const tab: Tab | null = state?.tabs.find((listed) => listed.id === state.active) ?? state?.tabs[0] ?? null;
  const narrow = useMediaQuery("(max-width: 1119px)");
  const [drawer, setDrawer] = useState<"left" | "right" | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [conversationOpen, setConversationOpen] = useState(true);
  const [showWorkspaces, setShowWorkspaces] = useState(false);
  const [defaultsOpen, setDefaultsOpen] = useState(false);
  const [importing, setImporting] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [target, setTarget] = useState<string | null>(null);
  const scrolls = useRef(new Map<string, number>());
  const scroller = useRef<HTMLDivElement | null>(null);
  const opened = useRef<string | null>(null);

  const byId = useMemo(() => new Map(state?.changes.map((change) => [change.id, change])), [state?.changes]);
  const entries = useMemo(() => tab?.entries ?? [], [tab?.entries]);
  const inTab = useMemo(
    () =>
      new Set(
        entries.flatMap((entry) =>
          isChange(entry)
            ? [entry.change, ...entry.prior]
            : entry.tries.filter((each) => !each.linked).map((each) => each.change),
        ),
      ),
    [entries],
  );
  const last = entries[entries.length - 1];
  // An unresolved search holds the branch's next position.
  const exploring = !!last && !isChange(last) && !last.adopted && !last.dismissed;

  // An empty project needs somewhere to import into. Opening a branch commissions nothing.
  const projectPath: string = state?.project?.path ?? "";
  useEffect(() => {
    if (state?.tabs.length === 0 && opened.current !== projectPath) {
      opened.current = projectPath;
      void act("open", { tip: null }).catch((error: unknown) => setProblem(errorText(error)));
    }
  }, [state?.tabs.length, projectPath, act]);

  // Each branch keeps its own reading position across polling and switching.
  const tabId = tab?.id ?? "";
  useLayoutEffect(() => {
    if (scroller.current) scroller.current.scrollTop = scrolls.current.get(tabId) ?? 0;
  }, [tabId]);

  // A jump waits for its card: the owning branch may still be arriving.
  useEffect(() => {
    const card = target ? document.getElementById(`change-${target}`) : null;
    if (!card) return;
    const frame = requestAnimationFrame(() => {
      card.scrollIntoView({ block: "start" });
      card.focus({ preventScroll: true });
      setTarget(null);
    });
    return () => cancelAnimationFrame(frame);
  }, [target, state]);

  // Alt+1..4 move between branches, the timeline, Studio and activity without a pointer.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const region = event.altKey ? REGIONS[event.code] : undefined;
      if (!region || document.querySelector('[role="dialog"]')) return;
      event.preventDefault();
      if (narrow) setDrawer(region === "region-branches" ? "left" : region === "region-studio" ? "right" : null);
      if (region === "region-branches") setSidebarOpen(true);
      if (region === "region-studio") setConversationOpen(true);
      requestAnimationFrame(() => {
        const element = document.getElementById(region);
        (element?.matches("[tabindex]")
          ? element
          : element?.querySelector<HTMLElement>("button,input,textarea,a[href]")
        )?.focus();
      });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [narrow]);

  // Leaving a branch, the project or the draft must never lose typing.
  const settleDraft = useRef<(() => Promise<boolean>) | null>(null);
  const register = useCallback((settle: (() => Promise<boolean>) | null) => {
    settleDraft.current = settle;
  }, []);
  const guarded = useCallback<Act>(
    async (...command) => {
      if (SETTLES.includes(command[0]) && !(await (settleDraft.current?.() ?? true))) {
        throw new Error("The draft could not be saved. Your edits are still here. Check the draft and try again.");
      }
      await act(...command);
      if (["open", "select", "restore", "archive"].includes(command[0])) setDrawer(null);
    },
    [act],
  );
  const attempt = useCallback<Act>(
    async (...command) => {
      setProblem(null);
      try {
        await guarded(...command);
      } catch (error) {
        setProblem(errorText(error));
      }
    },
    [guarded],
  );
  // A card in view is scrolled to. Otherwise its owning branch, never a copy of it, is selected first.
  const jump = useCallback(
    (id: string) => {
      setTarget(id);
      if (!inTab.has(id)) {
        void guarded("open", { tip: id }).catch((error: unknown) => {
          setProblem(errorText(error));
          setTarget(null);
        });
      }
    },
    [guarded, inTab],
  );

  const tool = useCallback<Act>(
    async (...command) => {
      const [action, args] = command;
      if (action === "open" && args && "tip" in args && typeof args.tip === "string" && !("from" in args)) {
        jump(args.tip);
        return;
      }
      await guarded(...command);
      if (action === "workspace" || action === "prepare") setShowWorkspaces(false);
      if (["workspace", "prepare", "draft", "submit", "fork_draft", "lock_sample"].includes(action))
        scroller.current?.scrollTo({ top: 0 });
    },
    [guarded, jump],
  );
  if (!state)
    return (
      <>
        <Box sx={{ flex: 1 }}>
          <LinearProgress />
        </Box>
        {scope && <ActivityPanel />}
      </>
    );
  const draftOpen = !!tab?.draft;
  const tip = tab?.tip ? byId.get(tab.tip) : undefined;
  const tipName = tip ? changeLabel(tip) : tab?.tip;
  const nextBasis = tab ? draftBasis(tab, tip) : null;
  const next = nextBasis ? byId.get(nextBasis) : undefined;
  const branchName = tab?.title || "this branch";
  const canDraft = !!tab && !busy && !tab.pending && !draftOpen && !tab.replying && !exploring;
  const startDraft = (kind: "instruction" | "edits") => {
    if (tab) void tool("draft", { tab: tab.id, kind, change: tab.tip }).catch((error) => setProblem(errorText(error)));
  };
  const starting = typeof tab?.pending === "string" && !byId.has(tab.pending);
  const basis = tab?.basis ? byId.get(tab.basis) : undefined;

  return (
    <PictureProvider studio={state} act={tool} busy={busy}>
      <Box
        component="header"
        sx={{
          display: "flex",
          alignItems: "center",
          gap: 1,
          px: 2,
          py: 0.75,
          flexWrap: "wrap",
          bgcolor: "background.paper",
          borderBottom: 1,
          borderColor: "divider",
        }}
      >
        <Typography variant="h6">Trellis</Typography>
        <Button
          size="small"
          aria-label="Projects"
          endIcon={<KeyboardArrowDown />}
          onClick={() => void attempt("close_project")}
        >
          <Typography noWrap variant="button" sx={{ maxWidth: "28vw" }}>
            {state.project?.name}
          </Typography>
        </Button>
        <Button size="small" onClick={() => (narrow ? setDrawer("left") : setSidebarOpen(!sidebarOpen))}>
          Branches
        </Button>
        <Button size="small" onClick={() => setDefaultsOpen(true)}>
          Defaults
        </Button>
        <Button size="small" aria-pressed={showWorkspaces} onClick={() => setShowWorkspaces(!showWorkspaces)}>
          Workspaces · {state.workspaces.filter((w) => !w.published).length}
        </Button>
        <Box sx={{ flex: 1 }} />
        {state.comfyui?.status === "ready" && (
          <Button size="small" href={state.comfyui.url} target="_blank" rel="noreferrer" color="success">
            Open ComfyUI
          </Button>
        )}
        <Button size="small" onClick={() => (narrow ? setDrawer("right") : setConversationOpen(!conversationOpen))}>
          Studio
        </Button>
      </Box>
      <Box sx={{ flex: 1, minHeight: 0, display: "flex", overflow: "hidden", bgcolor: "background.default" }}>
        <Side
          id="region-branches"
          label="Branches"
          component="nav"
          narrow={narrow}
          open={narrow ? drawer === "left" : sidebarOpen}
          toggle={{
            label: sidebarOpen ? "Collapse sidebar" : "Expand sidebar",
            onClick: () => (narrow ? setDrawer(null) : setSidebarOpen(!sidebarOpen)),
          }}
          edge="left"
          width={216}
          headerHeight={48}
          title={
            <Typography noWrap sx={{ fontSize: 14.5, fontWeight: 700 }}>
              Branches
            </Typography>
          }
        >
          <TabSidebar state={state} act={attempt} busy={busy} saveDraft={saveDraft} tab={tab} />
        </Side>

        <Box
          component="main"
          id="region-timeline"
          aria-label="Branch timeline"
          tabIndex={-1}
          sx={{
            flex: "1 1 560px",
            minWidth: 0,
            display: "flex",
            flexDirection: "column",
            bgcolor: "background.default",
            ...focusRing,
          }}
        >
          <Box
            sx={{
              flex: "none",
              minHeight: 48,
              px: 2,
              py: 0.5,
              display: "flex",
              alignItems: "center",
              gap: "10px",
              flexWrap: "wrap",
              borderBottom: 1,
              borderColor: "divider",
            }}
          >
            <Box sx={{ flex: 1, minWidth: 120 }}>
              <Typography component="h1" noWrap sx={{ fontSize: 19, fontWeight: 650, letterSpacing: "-.01em" }}>
                {tab?.title || state.project?.name}
              </Typography>
              {tab && (
                <Typography noWrap sx={quiet}>
                  {exploring
                    ? "Exploration in progress or awaiting a decision"
                    : nextBasis
                      ? `Based on “${next ? changeLabel(next) : nextBasis}”`
                      : "No parent · new workflow"}
                </Typography>
              )}
            </Box>
            <Button
              size="small"
              variant="outlined"
              disabled={!tab || draftOpen || busy}
              onClick={() => setImporting(true)}
            >
              Import
            </Button>
            <Button
              size="small"
              variant="contained"
              aria-label={`New change on ${branchName}`}
              disabled={!canDraft}
              onClick={() => startDraft("instruction")}
            >
              New change
            </Button>
            <Button
              size="small"
              variant="outlined"
              aria-label={`Exact edit on ${branchName}`}
              disabled={!canDraft}
              onClick={() => startDraft("edits")}
            >
              Exact edit
            </Button>
            <Button
              size="small"
              variant="outlined"
              aria-label={`New branch from ${tipName ?? "the tip"}`}
              disabled={!tab?.tip || busy}
              onClick={() => tab?.tip && void attempt("open", { tip: tab.tip, from: tab.id })}
            >
              New branch
            </Button>
            {draftOpen && (
              <Button onClick={() => document.getElementById("draft-slot")?.scrollIntoView()}>Return to draft</Button>
            )}
          </Box>

          {problem && (
            <Alert severity="error" onClose={() => setProblem(null)} sx={{ m: 2, mb: 0 }}>
              {problem}
            </Alert>
          )}
          {state.comfyui && state.comfyui.status !== "ready" && (
            <Alert severity={state.comfyui.status === "starting" ? "info" : "warning"} sx={{ m: 2, mb: 0 }}>
              {state.comfyui.status === "starting"
                ? "ComfyUI is starting. History and images are available. Wait before rendering or opening a workflow."
                : `ComfyUI is not running. ${state.comfyui.message ?? ""}`}
            </Alert>
          )}
          {state.errors.map((error) => (
            <Alert key={error} severity="warning" sx={{ m: 2, mb: 0 }}>
              {error}
            </Alert>
          ))}

          <Box
            ref={scroller}
            onScroll={(event) => scrolls.current.set(tabId, event.currentTarget.scrollTop)}
            sx={{
              flex: 1,
              minHeight: 0,
              overflow: "auto",
              px: { xs: 1, md: 2 },
              py: 1,
              display: "flex",
              flexDirection: "column",
              gap: 1,
            }}
          >
            {tab && (
              <Experiments
                key={tab.id + "-search"}
                state={state}
                act={guarded}
                busy={busy}
                saveDraft={saveDraft}
                tab={tab}
              />
            )}
            {tab && draftOpen && (
              <DraftSlot key={tab.draft?.draft_id} tab={tab} state={state} onJump={jump}>
                <DraftEditor state={state} act={tool} busy={busy} saveDraft={saveDraft} tab={tab} register={register} />
              </DraftSlot>
            )}
            <Workspaces state={state} act={tool} busy={busy} saveDraft={saveDraft} all={showWorkspaces} />
            {starting && <Typography sx={quiet}>Accepted work is starting…</Typography>}
            {tab &&
              [...entries].reverse().map((entry) =>
                isChange(entry) ? (
                  <Attempts key={entry.change} entry={entry} byId={byId} target={target}>
                    {(change) => (
                      <Box id={`change-${change.id}`} tabIndex={-1} sx={focusRing}>
                        <EvidenceCard
                          state={state}
                          act={tool}
                          busy={busy}
                          saveDraft={saveDraft}
                          change={change}
                          tab={tab}
                        />
                      </Box>
                    )}
                  </Attempts>
                ) : (
                  <Box key={entry.search} id={`exploration-${entry.search}`}>
                    <ExplorationCard
                      state={state}
                      act={tool}
                      busy={busy}
                      saveDraft={saveDraft}
                      tab={tab}
                      group={entry}
                      target={target}
                      onJump={jump}
                    />
                  </Box>
                ),
              )}
            {tab?.basis && (
              <Box sx={{ ...panel, display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap" }}>
                <Typography
                  sx={{ ...quiet, flex: 1 }}
                >{`This branch split from “${basis ? changeLabel(basis) : tab.basis}”. Earlier history stays with the branch that owns it.`}</Typography>
                <Button size="small" onClick={() => tab.basis && jump(tab.basis)}>
                  {`View basis${basis ? `: ${changeLabel(basis)}` : ""}`}
                </Button>
              </Box>
            )}
            {tab && !tab.basis && entries.length === 0 && !starting && !draftOpen && (
              <Box sx={{ p: 4, textAlign: "center" }}>
                <Typography sx={{ fontSize: 15, fontWeight: 600, mb: 0.5 }}>This branch has no changes yet</Typography>
                <Button variant="outlined" onClick={() => setImporting(true)}>
                  Import workflow
                </Button>
                <Button
                  variant="contained"
                  disabled={!canDraft}
                  onClick={() => startDraft("instruction")}
                  sx={{ m: 1 }}
                >
                  Describe a workflow
                </Button>
                <Typography sx={quiet}>Nothing starts until you approve a request.</Typography>
              </Box>
            )}
            {!tab && <Typography sx={quiet}>Open a branch to begin.</Typography>}
          </Box>
        </Box>

        <Side
          id="region-studio"
          label="Conversation"
          component="aside"
          narrow={narrow}
          open={narrow ? drawer === "right" : conversationOpen}
          toggle={{
            label: conversationOpen ? "Hide conversation" : "Show conversation",
            onClick: () => (narrow ? setDrawer(null) : setConversationOpen(!conversationOpen)),
          }}
          edge="right"
          width={300}
          headerHeight={48}
          title={
            <Typography component="h2" noWrap sx={{ fontWeight: 600, fontSize: 13.5 }}>
              Studio
            </Typography>
          }
        >
          {tab ? (
            <Conversation key={tab.id} state={state} act={guarded} busy={busy} saveDraft={saveDraft} tab={tab} />
          ) : null}
        </Side>

        {defaultsOpen && (
          <ProjectDefaults state={state} act={guarded} busy={busy} onClose={() => setDefaultsOpen(false)} />
        )}
        {importing && tab && (
          <ImportDialog project={state.project?.path} tab={tab} act={guarded} onClose={() => setImporting(false)} />
        )}
      </Box>
      <PictureDrawer state={state} />
      <Box id="region-activity" sx={{ display: "contents" }}>
        <ActivityPanel
          state={state}
          inTab={inTab}
          focus={null}
          onBrowse={jump}
          onTab={(id) => void attempt("select", { tab: id })}
        />
      </Box>
    </PictureProvider>
  );
}

/** A branch change with its replaced attempts folded underneath. A jump to one of them opens the fold. */
function Attempts({
  entry,
  byId,
  target,
  children,
}: {
  entry: Schema["BranchChange"];
  byId: Map<string, Change>;
  target: string | null;
  children: (change: Change) => ReactNode;
}) {
  const [shown, setOpen] = useState(false);
  // Opened during render so the jumped-to card is in the document before the jump looks for it.
  if (!shown && target !== null && entry.prior.includes(target)) setOpen(true);
  const change = byId.get(entry.change);
  const prior = entry.prior.flatMap((id) => byId.get(id) ?? []);
  return (
    <>
      {change ? children(change) : <Typography sx={quiet}>{`${entry.change} is no longer listed.`}</Typography>}
      {prior.length > 0 && (
        <Box sx={{ ml: 3, display: "flex", flexDirection: "column", gap: 1 }}>
          <Button
            size="small"
            color="inherit"
            aria-expanded={shown}
            onClick={() => setOpen(!shown)}
            sx={{ alignSelf: "flex-start" }}
          >
            {`${shown ? "Hide" : "Show"} prior attempts · ${prior.length}`}
          </Button>
          {shown && prior.map((each) => <Box key={each.id}>{children(each)}</Box>)}
        </Box>
      )}
    </>
  );
}

/** The draft at the next position: collapsible, and always naming the branch and the basis it extends. */
function DraftSlot({
  tab,
  state,
  onJump,
  children,
}: {
  tab: Tab;
  state: StudioProps["state"];
  onJump: (id: string) => void;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(true);
  const basisId = tab.draft?.parent;
  const basis = state.changes.find((change) => change.id === basisId);
  return (
    <Box
      id="draft-slot"
      component="section"
      aria-label="Draft"
      sx={{ ...panel, display: "flex", flexDirection: "column", gap: 1 }}
    >
      <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap" }}>
        <Typography sx={{ flex: 1, fontSize: 13.5, fontWeight: 600 }}>
          {`Draft on “${tab.title || "this branch"}” · basis ${basisId ? `“${basis ? changeLabel(basis) : basisId}”` : "none (a new workflow)"}`}
        </Typography>
        {basisId && (
          <Button size="small" onClick={() => onJump(basisId)}>
            View basis
          </Button>
        )}
        <Button size="small" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Collapse draft" : "Expand draft"}
        </Button>
      </Box>
      {/* Hidden rather than unmounted so edits and the pending save survive collapsing. */}
      <Box sx={{ display: open ? "block" : "none" }}>{children}</Box>
    </Box>
  );
}

/** Import an existing workflow by its path or by uploading it. Nothing starts until the draft is approved. */
function ImportDialog({
  project,
  tab,
  act,
  onClose,
}: Pick<StudioProps, "act"> & { project: string | undefined; tab: Tab; onClose: () => void }) {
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
      const stored = await storeFile(file, project);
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
        <TextField
          label="Workflow path"
          value={path}
          onChange={(event) => setPath(event.target.value)}
          disabled={working}
          size="small"
          fullWidth
          slotProps={{ htmlInput: { spellCheck: false } }}
        />
        <Button component="label" variant="outlined" disabled={working} sx={{ alignSelf: "flex-start" }}>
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
  narrow,
  id,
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
  id: string;
  label: string;
  narrow: boolean;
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
  const content = (
    <Box
      component={component}
      id={id}
      tabIndex={-1}
      aria-label={label}
      sx={{
        ...focusRing,
        flex: narrow ? 1 : `0 0 ${width}px`,
        minWidth: 0,
        display: "flex",
        flexDirection: "column",
        bgcolor: "background.paper",
        [edge === "left" ? "borderRight" : "borderLeft"]: 1,
        borderColor: "divider",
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
          borderBottom: 1,
          borderColor: "divider",
        }}
      >
        {open && <Box sx={{ minWidth: 0, flex: 1, px: edge === "left" ? "4px" : 0 }}>{title}</Box>}
        <IconButton
          aria-label={toggle.label}
          aria-expanded={open}
          onClick={toggle.onClick}
          size="small"
          sx={{ color: "text.secondary" }}
        >
          {pointsLeft ? <ChevronLeft fontSize="small" /> : <ChevronRight fontSize="small" />}
        </IconButton>
      </Box>
      <Box sx={{ flex: 1, minHeight: 0, display: open ? "flex" : "none", flexDirection: "column", overflow: "auto" }}>
        {children}
      </Box>
    </Box>
  );
  if (!narrow) return open ? content : null;
  return (
    <Drawer
      anchor={edge}
      open={open}
      onClose={toggle.onClick}
      slotProps={{ paper: { sx: { width, maxWidth: "95vw" } } }}
    >
      {content}
    </Drawer>
  );
}
