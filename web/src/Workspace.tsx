import { checkAssignment } from "./media";
import { Group, Panel, Separator, usePanelRef } from "react-resizable-panels";
import { ProjectFiles } from "./ProjectFiles";
import { inputName, withPaths } from "./EditFields";
import ListItemText from "@mui/material/ListItemText";
import Add from "@mui/icons-material/Add";
import EditOutlined from "@mui/icons-material/EditOutlined";
import FileDownloadOutlined from "@mui/icons-material/FileDownloadOutlined";
import SettingsOutlined from "@mui/icons-material/SettingsOutlined";
import VerticalSplitOutlined from "@mui/icons-material/VerticalSplitOutlined";
import KeyboardArrowDown from "@mui/icons-material/KeyboardArrowDown";
import { upload as storeFile, type Act, type Upload } from "./studio";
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
  Menu,
  MenuItem,
  InputBase,
  Tooltip,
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
import { TabSidebar, changeLabel } from "./TabSidebar";
import { mono, panel, quiet, sidebarColor } from "./theme";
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
  const branches = usePanelRef();
  const chat = usePanelRef();
  const [menu, setMenu] = useState<HTMLElement | null>(null);
  const [explore, setExplore] = useState<string | false>(false);
  const returnTo = useRef<{ top: number; focus: HTMLElement | null } | null>(null);
  const [showWorkspaces, setShowWorkspaces] = useState(false);
  const [defaultsOpen, setDefaultsOpen] = useState(false);
  const [importing, setImporting] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [target, setTarget] = useState<string | null>(null);
  const history = useRef<HTMLDivElement | null>(null);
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

  // No stored offset means follow the tail, including images that finish loading later.
  const tabId = tab?.id ?? "";
  const follow = useCallback(() => {
    scrolls.current.delete(tabId);
    const view = scroller.current;
    if (view) view.scrollTop = view.scrollHeight;
  }, [tabId]);
  useLayoutEffect(() => {
    const view = scroller.current;
    const content = history.current;
    if (!view || !content) return;
    view.scrollTop = scrolls.current.get(tabId) ?? view.scrollHeight;
    const resize = new ResizeObserver(() => {
      if (!scrolls.current.has(tabId)) view.scrollTop = view.scrollHeight;
    });
    resize.observe(view);
    resize.observe(content);
    return () => resize.disconnect();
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
      if (region === "region-branches") branches.current?.expand();
      if (region === "region-studio") chat.current?.expand();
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
  }, [branches, chat, narrow]);

  // Leaving a branch, the project or the draft must never lose typing.
  const settleDraft = useRef<(() => Promise<boolean>) | null>(null);
  const register = useCallback((settle: (() => Promise<boolean>) | null) => {
    settleDraft.current = settle;
  }, []);
  const lastDraftFocus = useRef<HTMLElement | null>(null);
  const openExplore = async (start: string) => {
    const trigger = lastDraftFocus.current?.isConnected
      ? lastDraftFocus.current
      : document.querySelector<HTMLElement>('[aria-label="Projects"]');
    const top = scroller.current?.scrollTop ?? 0;
    if (!(await (settleDraft.current?.() ?? true))) {
      setProblem("Couldn’t save the draft. Please retry.");
      return;
    }
    if (scroller.current?.dataset.tab !== tabId) return;
    scrolls.current.set(tabId, top);
    returnTo.current = { top, focus: trigger };
    setExplore(start);
    requestAnimationFrame(() => {
      const setup = document.getElementById("explore-setup");
      setup?.scrollIntoView?.({ block: "start" });
      if (scroller.current) scrolls.current.set(tabId, scroller.current.scrollTop);
      setup?.focus({ preventScroll: true });
    });
  };
  const closeExplore = () => {
    setExplore(false);
    const previous = returnTo.current;
    if (previous)
      requestAnimationFrame(() => {
        const view = scroller.current;
        if (!view || view.dataset.tab !== tabId) return;
        scrolls.current.set(tabId, previous.top);
        view.scrollTop = previous.top;
        previous.focus?.focus({ preventScroll: true });
      });
  };
  const guarded = useCallback<Act>(
    async (...command) => {
      if (SETTLES.includes(command[0]) && !(await (settleDraft.current?.() ?? true))) {
        throw new Error("The draft could not be saved. Your edits are still here. Check the draft and try again.");
      }
      await act(...command);
      if (["open", "select", "restore", "archive"].includes(command[0])) {
        setDrawer(null);
        setExplore(false);
      }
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
      if (["workspace", "prepare", "draft", "submit", "fork_draft", "lock_sample"].includes(action)) follow();
    },
    [guarded, jump, follow],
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
  const workspaces = state.workspaces.filter((w) => !w.published).length;
  const empty = tab && !tab.basis && !entries.length && !tab.pending && !draftOpen;
  const branchName = tab?.title || "this branch";
  const canDraft = !!tab && !busy && !tab.pending && !draftOpen && !tab.replying && !exploring;
  const startDraft = (instruction?: string, file?: Upload) => {
    if (tab)
      void tool("draft", {
        tab: tab.id,
        kind: "instruction",
        change: tab.tip,
        instruction,
        ...(file ? { inputs: withPaths({}, inputName(file.name, {}), [file.path]) } : {}),
      }).catch((error) => setProblem(errorText(error)));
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
          minHeight: "clamp(50px, 4vw, 62px)",
          flexWrap: "wrap",
          bgcolor: sidebarColor,
          borderBottom: 1,
          borderColor: "divider",
        }}
      >
        <img src="/trellis-mark.svg" width={25} alt="" />
        <Typography variant="h6">Trellis</Typography>
        <Typography color="text.secondary" sx={{ mx: 1 }}>
          /
        </Typography>
        <Button
          color="inherit"
          aria-label="Projects"
          aria-haspopup="menu"
          aria-expanded={!!menu}
          endIcon={<KeyboardArrowDown />}
          onClick={(e) => setMenu(e.currentTarget)}
        >
          <Typography noWrap variant="button" sx={{ maxWidth: "28vw" }}>
            {state.project?.name}
          </Typography>
        </Button>
        <Menu anchorEl={menu} open={!!menu} onClose={() => setMenu(null)} onClick={() => setMenu(null)}>
          <MenuItem onClick={() => void attempt("close_project")}>Switch project</MenuItem>
          <MenuItem disabled={busy} onClick={() => void attempt("open", { tip: null })}>
            <ListItemText primary="New empty branch" secondary="No changes or Chat history" />
          </MenuItem>
          <MenuItem disabled={!tab || draftOpen || busy} onClick={() => setImporting(true)}>
            Import workflow
          </MenuItem>
          {state.optimus?.description && tab && (
            <MenuItem
              disabled={busy || explore !== false}
              onClick={() => {
                void openExplore(tab.tip && byId.get(tab.tip)?.eligible ? tab.tip : "");
              }}
            >
              Explore
            </MenuItem>
          )}
          {state.comfyui?.status === "ready" && (
            <MenuItem component="a" href={state.comfyui.url} target="_blank" rel="noreferrer">
              Open ComfyUI
            </MenuItem>
          )}
        </Menu>
        <Box sx={{ flex: 1 }} />
        {narrow && (
          <Button color="inherit" onClick={() => setDrawer("left")}>
            Branches
          </Button>
        )}
        {workspaces > 0 && (
          <Button
            color="inherit"
            aria-pressed={showWorkspaces}
            onClick={() => {
              setShowWorkspaces(!showWorkspaces);
              follow();
            }}
          >
            Workspaces · {workspaces}
          </Button>
        )}
        {narrow && (
          <Button color="inherit" onClick={() => setDrawer("right")}>
            Chat
          </Button>
        )}
        <Tooltip title="Project settings">
          <IconButton aria-label="Project settings" onClick={() => setDefaultsOpen(true)}>
            <SettingsOutlined fontSize="small" />
          </IconButton>
        </Tooltip>
      </Box>
      <Group orientation="horizontal" style={{ flex: 1, minHeight: 0 }}>
        <Side
          id="region-branches"
          label="Branches"
          component="nav"
          narrow={narrow}
          panelRef={branches}
          drawerOpen={drawer === "left"}
          onClose={() => setDrawer(null)}
          edge="left"
        >
          <TabSidebar
            onLocate={(id) => {
              setDrawer(null);
              if (id === "draft-slot" && explore !== false) {
                closeExplore();
                return;
              }
              requestAnimationFrame(() => {
                const item = document.getElementById(id);
                item?.scrollIntoView({ block: "start" });
                item?.focus({ preventScroll: true });
              });
            }}
            state={state}
            act={attempt}
            busy={busy}
            saveDraft={saveDraft}
            tab={tab}
          />
        </Side>

        {!narrow && <DividerHandle label="Resize branches" reset={() => branches.current?.resize("16.25%")} />}
        <Panel id="center" minSize={narrow ? 0 : 480}>
          <Box
            component="main"
            id="region-timeline"
            aria-label="Branch timeline"
            tabIndex={-1}
            sx={{
              height: "100%",
              container: "center / inline-size",
              minWidth: 0,
              display: "flex",
              flexDirection: "column",
              bgcolor: "background.default",
              ...focusRing,
            }}
          >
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
              data-tab={tabId}
              onFocusCapture={(event) => {
                if (event.target.closest("#draft-slot")) lastDraftFocus.current = event.target;
              }}
              onClickCapture={({ currentTarget: view }) => {
                // Expansion is inspection. Keep the clicked heading in place as its content grows.
                scrolls.current.set(tabId, view.scrollTop);
                requestAnimationFrame(() => {
                  if (view.scrollHeight - view.clientHeight - view.scrollTop < 8) scrolls.current.delete(tabId);
                });
              }}
              onScroll={({ currentTarget: view }) => {
                if (view.scrollHeight - view.clientHeight - view.scrollTop < 8) scrolls.current.delete(tabId);
                else scrolls.current.set(tabId, view.scrollTop);
              }}
              sx={{ flex: 1, minHeight: 0, overflow: "auto" }}
            >
              <Box
                ref={history}
                sx={{
                  mx: "auto",
                  maxWidth: 1340,
                  pt: "clamp(16px, 2cqw, 34px)",
                  pb: 3,
                  pr: "clamp(16px, 4cqw, 62px)",
                  pl: "clamp(51px, 6cqw, 86px)",
                  "@container center (max-width: 520px)": { px: 1 },
                  display: "flex",
                  flexDirection: "column",
                  gap: "clamp(13px, 1.6cqw, 22px)",
                }}
              >
                {tab?.basis && (
                  <Button size="small" sx={{ alignSelf: "flex-start" }} onClick={() => tab.basis && jump(tab.basis)}>
                    {`View basis: ${basis ? changeLabel(basis) : tab.basis}`}
                  </Button>
                )}
                {tab &&
                  entries.map((entry, index) => (
                    <TimelineItem key={isChange(entry) ? entry.change : entry.search} number={index + 1}>
                      {isChange(entry) ? (
                        <Attempts key={entry.change} entry={entry} byId={byId} target={target}>
                          {(change) => (
                            <Box id={`change-${change.id}`} tabIndex={-1} sx={focusRing}>
                              <EvidenceCard
                                state={state}
                                act={tool}
                                busy={busy}
                                saveDraft={saveDraft}
                                change={change}
                                onExplore={
                                  state.optimus?.description && explore === false
                                    ? () => void openExplore(change.id)
                                    : undefined
                                }
                                tab={tab}
                              />
                            </Box>
                          )}
                        </Attempts>
                      ) : (
                        <Box key={entry.search} tabIndex={-1} id={`exploration-${entry.search}`}>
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
                      )}
                    </TimelineItem>
                  ))}
                {starting && <Typography sx={quiet}>Accepted work is starting…</Typography>}
                <Workspaces state={state} act={tool} busy={busy} saveDraft={saveDraft} all={showWorkspaces} />
                {tab && (explore !== false || state.optimus?.error) && (
                  <Box id="explore-setup" tabIndex={-1}>
                    <Experiments
                      key={tab.id}
                      state={state}
                      act={guarded}
                      busy={busy}
                      saveDraft={saveDraft}
                      tab={tab}
                      open={explore !== false}
                      startAt={explore || undefined}
                      onClose={closeExplore}
                    />
                  </Box>
                )}
                {tab && draftOpen && (
                  <TimelineItem hidden={explore !== false}>
                    <DraftEditor
                      state={state}
                      act={tool}
                      busy={busy}
                      saveDraft={saveDraft}
                      tab={tab}
                      register={register}
                    />
                  </TimelineItem>
                )}
                {empty && (
                  <Box hidden={explore !== false}>
                    <FirstChange
                      project={projectPath}
                      key={tab.id}
                      disabled={!canDraft}
                      onStart={startDraft}
                      onImport={() => setImporting(true)}
                    />
                  </Box>
                )}
                {!empty && canDraft && explore === false && (
                  <Button
                    startIcon={<Add />}
                    sx={{ alignSelf: "center" }}
                    aria-label={`New change on ${branchName}`}
                    onClick={() => startDraft()}
                  >
                    New change
                  </Button>
                )}
                {!tab && <Typography sx={quiet}>Open a branch to begin.</Typography>}
              </Box>
            </Box>
          </Box>
        </Panel>
        {!narrow && <DividerHandle label="Resize chat" reset={() => chat.current?.resize("26%")} />}
        <Side
          id="region-studio"
          label="Chat"
          component="aside"
          narrow={narrow}
          panelRef={chat}
          drawerOpen={drawer === "right"}
          onClose={() => setDrawer(null)}
          edge="right"
          context={branchName}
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
      </Group>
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

function TimelineItem({ number, children, hidden }: { number?: number; children: ReactNode; hidden?: boolean }) {
  return (
    <Box
      hidden={hidden}
      sx={{
        position: "relative",
        "&:has(+ [data-step])::before": {
          content: '""',
          position: "absolute",
          top: 27,
          left: -27,
          bottom: -40,
          width: "1px",
          bgcolor: "divider",
        },
      }}
      data-step=""
    >
      <Box
        aria-hidden
        sx={{
          ...mono,
          position: "absolute",
          top: 13,
          left: -40,
          width: 27,
          height: 27,
          display: "grid",
          placeItems: "center",
          borderRadius: "50%",
          bgcolor: "background.paper",
          border: 1,
          borderColor: number ? "divider" : "primary.dark",
          color: number ? "text.primary" : "primary.main",
          "@container center (max-width: 520px)": { display: "none" },
        }}
      >
        {number ? String(number).padStart(2, "0") : <EditOutlined sx={{ fontSize: 15 }} />}
      </Box>
      {children}
    </Box>
  );
}

function FirstChange({
  project,
  disabled,
  onStart,
  onImport,
}: {
  disabled: boolean;
  project: string;
  onStart: (instruction: string, file?: Upload) => void;
  onImport: () => void;
}) {
  const [text, setText] = useState("");
  const [attached, setAttached] = useState<Upload>();
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const attach = async (file: File) => {
    setUploading(true);
    setError("");
    try {
      const stored = await storeFile(file, project);
      checkAssignment(stored.media);
      setAttached(stored);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setUploading(false);
    }
  };
  return (
    <Box
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        const file = e.dataTransfer.files[0];
        if (file && !disabled && !uploading) void attach(file);
      }}
      sx={{ width: "100%", maxWidth: 550, mx: "auto", mt: "clamp(0px, 11vh, 140px)", textAlign: "center" }}
    >
      <img src="/trellis-empty.svg" alt="" width={114} />
      <Typography variant="h4" component="h1" sx={{ my: 2, fontSize: "clamp(22px, 4cqw, 32px)" }}>
        What should this workflow make?
      </Typography>
      <Box sx={{ ...panel, p: 2.5, "&:focus-within": { borderColor: "primary.main" } }}>
        <InputBase
          multiline
          fullWidth
          minRows={3}
          value={text}
          onChange={(e) => setText(e.target.value)}
          disabled={disabled}
          placeholder="Describe a workflow…"
          inputProps={{ "aria-label": "Describe a workflow" }}
        />
        <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", mt: 1, flexWrap: "wrap" }}>
          {attached && (
            <Button sx={{ width: "100%" }} onClick={() => setAttached(undefined)} disabled={disabled || uploading}>
              Build input · {attached.name} ×
            </Button>
          )}
          {error && <Alert severity="error">{error}</Alert>}
          <Button component="label" disabled={disabled || uploading} startIcon={<Add />}>
            {uploading ? "Uploading…" : "Attach file"}
            <input
              hidden
              type="file"
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (file) void attach(file);
              }}
            />
          </Button>
          <ProjectFiles project={project} disabled={disabled || uploading} choose={setAttached} />
          <Button startIcon={<FileDownloadOutlined />} onClick={onImport} disabled={disabled || uploading}>
            Import workflow
          </Button>
          <Button variant="contained" onClick={() => onStart(text, attached)} disabled={disabled || uploading}>
            Start draft
          </Button>
        </Box>
      </Box>
    </Box>
  );
}

function DividerHandle({ label, reset }: { label: string; reset: () => void }) {
  return (
    <Box
      component={Separator}
      aria-label={label}
      onDoubleClick={reset}
      sx={{
        width: "1px",
        bgcolor: "divider",
        display: "grid",
        placeItems: "center",
        "&::before": { content: '""', width: 3, height: 44, borderRadius: 1, bgcolor: "action.disabled" },
        "&:focus-visible, &:hover": { bgcolor: "primary.main" },
      }}
    />
  );
}

function Side({
  narrow,
  id,
  label,
  component,
  panelRef,
  drawerOpen,
  onClose,
  edge,
  context,
  children,
}: {
  id: string;
  label: string;
  narrow: boolean;
  component: "nav" | "aside";
  panelRef: ReturnType<typeof usePanelRef>;
  drawerOpen: boolean;
  onClose: () => void;
  edge: "left" | "right";
  context?: string;
  children: ReactNode;
}) {
  const [collapsed, setCollapsed] = useState(false);
  const left = edge === "left";
  const open = narrow || !collapsed;
  const toggle = () => {
    if (narrow) onClose();
    else if (open) panelRef.current?.collapse();
    else panelRef.current?.expand();
  };
  const content = (
    <Box
      component={component}
      id={id}
      tabIndex={-1}
      aria-label={label}
      sx={{
        ...focusRing,
        height: "100%",
        minWidth: 0,
        display: "flex",
        flexDirection: "column",
        bgcolor: sidebarColor,
      }}
    >
      <Box
        sx={{
          minHeight: 56,
          display: "flex",
          flexDirection: left ? "row" : "row-reverse",
          alignItems: "center",
          justifyContent: open ? "space-between" : "center",
          gap: 1,
          px: open ? 1.5 : 0,
          borderBottom: left ? 0 : 1,
          borderColor: "divider",
        }}
      >
        {open && (
          <Typography component="h2" variant="subtitle1">
            {label}
          </Typography>
        )}
        {open && context && (
          <Typography noWrap sx={{ ...quiet, flex: 1, order: -1 }}>
            {context}
          </Typography>
        )}
        <IconButton
          aria-label={open ? "Collapse " + label : "Expand " + label}
          aria-expanded={open}
          onClick={toggle}
          size="small"
        >
          <VerticalSplitOutlined fontSize="small" sx={{ transform: left ? "rotate(180deg)" : undefined }} />
        </IconButton>
      </Box>
      <Box sx={{ flex: 1, minHeight: 0, display: open ? "flex" : "none", flexDirection: "column", overflow: "auto" }}>
        {children}
      </Box>
    </Box>
  );
  if (narrow)
    return (
      <Drawer
        anchor={edge}
        open={drawerOpen}
        onClose={onClose}
        slotProps={{ paper: { sx: { width: left ? 270 : 390, maxWidth: "95vw" } } }}
      >
        {content}
      </Drawer>
    );
  return (
    <Panel
      id={edge}
      panelRef={panelRef}
      collapsible
      collapsedSize={40}
      defaultSize={left ? "16.25%" : "26%"}
      minSize={left ? 196 : 304}
      maxSize={left ? 410 : 650}
      onResize={({ inPixels }) => setCollapsed(inPixels > 0 && inPixels < 80)}
    >
      {content}
    </Panel>
  );
}
