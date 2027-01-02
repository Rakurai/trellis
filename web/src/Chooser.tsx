import { Add, Close, ExpandMore, FolderOpen, FolderOutlined, GridView, MoreHoriz, ViewList } from "@mui/icons-material";
import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Alert,
  Box,
  Button,
  ButtonBase,
  Chip,
  CircularProgress,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  IconButton,
  List,
  ListItem,
  ListItemButton,
  ListItemText,
  Menu,
  MenuItem,
  Stack,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from "@mui/material";
import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { parseExact, stringifyExact } from "./numbers";
import { fieldsOf, type FieldError, listDirectories, type StudioProps } from "./studio";
import { type WorkflowChoice, UploadButton, useStaleWorkflow, WorkflowPicker, workflowStem } from "./WorkflowPicker";
import { mono, quiet, viewportHeight } from "./theme";

/** A dialog form that lets the body scroll while the title and action row stay in view. */
const dialogForm = { display: "flex", flexDirection: "column", flex: "1 1 auto", minHeight: 0 } as const;

const isPath = (directory: string) => directory.startsWith("/") || directory.startsWith("~");
/** A folder name from a project name: lower case, each run of other characters becomes one hyphen. */
const folderName = (name: string) =>
  name
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, "-")
    .replace(/^-|-$/g, "");
const join = (root: string, name: string) => `${root.trim().replace(/\/+$/, "")}/${folderName(name)}`;
const asRecord = (value: unknown): Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value) ? Object.fromEntries(Object.entries(value)) : {};

/** A picked file names its version; a typed path has none. */
const withVersion = ({ path, version }: { path: string; version?: string }) =>
  version === undefined ? { path } : { path, version };

type Failed = { text: string; fields: FieldError[] };

function message(error: unknown): Failed {
  return { text: error instanceof Error ? error.message : "The studio could not do that.", fields: fieldsOf(error) };
}

/** The defaults text as an object, or null while it is not a JSON object. */
function parseDefaults(text: string): Record<string, unknown> | null {
  try {
    const parsed: unknown = parseExact(text.trim() === "" ? "{}" : text, { largeIntegers: "raw" });
    return typeof parsed === "object" && parsed !== null && !Array.isArray(parsed) ? asRecord(parsed) : null;
  } catch {
    return null;
  }
}

/** The service allowances the operator works within, as the service reports them. */
function allowances(limits: Record<string, unknown>, adapter: unknown): string[] {
  const defaults = asRecord(limits.defaults);
  const ceilings = asRecord(limits.ceilings);
  const lines = Object.keys(ceilings).map(
    (key) => `${key} ${String(defaults[key] ?? "")} (up to ${String(ceilings[key])})`,
  );
  const capacity = Object.entries(asRecord(limits.capacity)).map(([key, value]) => `${key} ${String(value)}`);
  const own = Object.entries(asRecord(adapter)).map(([key, value]) => `${key} ${JSON.stringify(value)}`);
  return [...lines, ...capacity, ...own];
}

function Failure({ failure }: { failure: Failed | null }) {
  if (!failure) return null;
  return (
    <Alert severity="error">
      {[...new Set(failure.fields.map((entry) => entry.message))].join(" ") || failure.text}
    </Alert>
  );
}

/** Browse local folders from the service, without a native dialog. */
function FolderBrowser({
  start,
  onChoose,
  disabled,
}: {
  start: string;
  onChoose: (path: string) => void;
  disabled: boolean;
}) {
  const [path, setPath] = useState(start);
  const listing = useQuery({ queryKey: ["directories", path], queryFn: ({ signal }) => listDirectories(path, signal) });
  if (listing.isPending) return <CircularProgress size={18} aria-label="Loading folders" />;
  if (listing.isError) {
    return (
      <Alert
        severity="error"
        action={
          <Button color="inherit" size="small" onClick={() => setPath("")}>
            Browse home
          </Button>
        }
      >
        {listing.error.message}
      </Alert>
    );
  }
  const { path: here, parent, entries } = listing.data;
  return (
    <Box sx={{ border: 1, borderColor: "divider", borderRadius: 1 }}>
      <Box sx={{ display: "flex", alignItems: "center", gap: 1, p: 1, flexWrap: "wrap" }}>
        <Button size="small" disabled={parent === null} onClick={() => parent !== null && setPath(parent)}>
          Up
        </Button>
        <Typography sx={{ ...quiet, ...mono, flex: 1, overflowWrap: "anywhere" }}>{here}</Typography>
        <Button size="small" variant="outlined" disabled={disabled} onClick={() => onChoose(here)}>
          Use this folder
        </Button>
      </Box>
      <List dense aria-label={`Folders in ${here}`} sx={{ maxHeight: "min(220px, 30vh)", overflow: "auto", py: 0 }}>
        {entries.length === 0 && (
          <ListItem>
            <ListItemText secondary="No folders here." />
          </ListItem>
        )}
        {entries.map((entry) => (
          <ListItem
            key={entry.path}
            disablePadding
            secondaryAction={entry.project ? <Chip size="small" variant="outlined" label="Project" /> : undefined}
          >
            <ListItemButton onClick={() => setPath(entry.path)}>
              <ListItemText primary={entry.name} />
            </ListItemButton>
          </ListItem>
        ))}
      </List>
    </Box>
  );
}

function OpenDialog({
  state,
  act,
  busy,
  onClose,
}: Pick<StudioProps, "state" | "act" | "busy"> & { onClose: () => void }) {
  const [directory, setDirectory] = useState(state.suggested_directory);
  const [browsing, setBrowsing] = useState(false);
  const [failure, setFailure] = useState<Failed | null>(null);
  const valid = isPath(directory.trim());
  const pathError = failure?.fields.find((entry) => entry.field === "path" || entry.field.endsWith(".path"))?.message;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setFailure(null);
    try {
      await act("open_project", { path: directory.trim() });
    } catch (error) {
      setFailure(message(error));
    }
  };

  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm">
      <Box component="form" onSubmit={submit} sx={dialogForm}>
        <DialogTitle>Open a project folder</DialogTitle>
        <DialogContent sx={{ display: "flex", flexDirection: "column", gap: 2, pt: 1 }}>
          <TextField
            autoFocus
            fullWidth
            label="Project directory"
            value={directory}
            onChange={(event) => {
              setFailure(null);
              setDirectory(event.target.value);
            }}
            disabled={busy}
            sx={{ mt: 1 }}
            error={pathError !== undefined || (directory.trim() !== "" && !valid)}
            helperText={
              pathError ??
              (directory.trim() !== "" && !valid
                ? "Use an absolute path, or start with ~ for your home folder."
                : undefined)
            }
            slotProps={{ htmlInput: { spellCheck: false } }}
          />
          <Box>
            <Button size="small" color="inherit" onClick={() => setBrowsing((open) => !open)} aria-expanded={browsing}>
              {browsing ? "Hide folders" : "Browse folders"}
            </Button>
          </Box>
          {browsing && (
            <FolderBrowser
              start={directory === state.suggested_directory ? "" : directory.startsWith("/") ? directory : ""}
              disabled={busy}
              onChoose={(path) => {
                setFailure(null);
                setDirectory(path);
              }}
            />
          )}
          {!pathError && <Failure failure={failure} />}
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 3 }}>
          <Button color="inherit" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="contained" disabled={busy || !valid}>
            Open project
          </Button>
        </DialogActions>
      </Box>
    </Dialog>
  );
}

function CreateDialog({
  state,
  act,
  busy,
  existing,
  initialStart,
  onClose,
}: Pick<StudioProps, "state" | "act" | "busy"> & {
  existing: string[];
  initialStart: "empty" | "workflow";
  onClose: () => void;
}) {
  const [name, setName] = useState<string | null>(null);
  const [start, setStart] = useState<"empty" | "workflow">(initialStart);
  const stale = useStaleWorkflow();
  const [choice, setChoice] = useState<WorkflowChoice>({ path: "" });
  const [reading, setReading] = useState(false);
  const [uploaded, setUploaded] = useState<{ name: string; content: string } | null>(null);
  const [root, setRoot] = useState(state.suggested_directory);
  const [editing, setEditing] = useState(false);
  const [browsing, setBrowsing] = useState(false);
  const [adapter, setAdapter] = useState<string | null>(null);
  const [defaults, setDefaults] = useState<string | null>(null);
  const [failure, setFailure] = useState<Failed | null>(null);

  const fromWorkflow = start === "workflow";
  const source = !fromWorkflow
    ? null
    : uploaded ?? (choice.path.trim() === "" ? null : { path: choice.path.trim(), version: choice.version });
  // Until the operator types a name, the chosen file's name stands in for it.
  const suggestion = source === null ? "" : workflowStem("path" in source ? source.path : source.name);
  const shownName = name ?? suggestion;
  const clean = shownName.trim();
  const directory = join(root, shownName);
  const chosenAdapter = adapter ?? state.adapters[0] ?? "";
  const defaultsText = defaults ?? stringifyExact(state.description?.defaults ?? {}, 2);
  const parsedDefaults = parseDefaults(defaultsText);
  const sampleKey = parsedDefaults && "samples" in parsedDefaults && !("count" in parsedDefaults) ? "samples" : "count";
  const fieldError = (field: string) =>
    failure?.fields.find((entry) => entry.field === field || entry.field.endsWith(`.${field}`))?.message;

  const namedFolder = folderName(clean) !== "";
  const duplicate = namedFolder && existing.includes(directory);
  const validRoot = isPath(root.trim());
  const canCreate =
    namedFolder &&
    !duplicate &&
    validRoot &&
    chosenAdapter !== "" &&
    parsedDefaults !== null &&
    !reading &&
    (!fromWorkflow || source !== null);

  const setNumber = (key: string, text: string) => {
    if (!parsedDefaults) return;
    const next = { ...parsedDefaults };
    if (text === "") delete next[key];
    else next[key] = Number(text);
    setDefaults(stringifyExact(next, 2));
  };

  const readUpload = async (file: File) => {
    setFailure(null);
    setUploaded(null);
    setChoice({ path: "" });
    stale.clear();
    setReading(true);
    try {
      if (file.size > 64 * 1024 * 1024) throw new Error("Workflow exceeds the 64 MiB limit.");
      setUploaded({ name: file.name, content: await file.text() });
    } catch (error) {
      setFailure(message(error));
    } finally {
      setReading(false);
    }
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!canCreate) return;
    setFailure(null);
    try {
      await act("create", {
        path: directory,
        name: clean,
        adapter: chosenAdapter,
        defaults: parsedDefaults,
        ...(source === null
          ? {}
          : { workflow: "path" in source ? withVersion(source) : source }),
      });
    } catch (error) {
      if (stale.refused(error)) {
        // Keep the name the operator sees, even one borrowed from the file, then require a fresh selection.
        setName(shownName);
        setChoice({ path: "" });
      } else setFailure(message(error));
    }
  };

  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm">
      <Box component="form" onSubmit={submit} sx={dialogForm}>
        <DialogTitle>New project</DialogTitle>
        <DialogContent sx={{ display: "flex", flexDirection: "column", gap: 2, pt: 1 }}>
          <TextField
            autoFocus
            fullWidth
            label="Project name"
            value={shownName}
            onChange={(event) => {
              setFailure(null);
              setName(event.target.value);
            }}
            disabled={busy}
            sx={{ mt: 1 }}
            error={(clean !== "" && !namedFolder) || duplicate || fieldError("name") !== undefined}
            helperText={
              duplicate
                ? "That project folder already exists."
                : clean !== "" && !namedFolder
                  ? "Include a letter or number."
                  : fieldError("name")
            }
          />
          <ToggleButtonGroup
            size="small"
            exclusive
            fullWidth
            value={start}
            onChange={(_event, next: "empty" | "workflow" | null) => {
              if (next) {
                setFailure(null);
                setStart(next);
              }
            }}
            disabled={busy || reading}
            aria-label="Starting point"
          >
            <ToggleButton value="empty">Empty</ToggleButton>
            <ToggleButton value="workflow">From workflow</ToggleButton>
          </ToggleButtonGroup>
          {fromWorkflow && (
            <>
              <Typography variant="body2" color="text.secondary">
                The project keeps an independent copy of the workflow.
              </Typography>
              <WorkflowPicker
                choice={uploaded ? { path: "" } : choice}
                stale={stale.stale}
                onChoose={(next) => {
                  setFailure(null);
                  setUploaded(null);
                  stale.clear();
                  setChoice(next);
                }}
                disabled={busy || reading}
              />
              <Stack direction="row" spacing={1} sx={{ alignItems: "center", flexWrap: "wrap" }} useFlexGap>
                <UploadButton disabled={busy || reading} onFile={(file) => void readUpload(file)}>
                  {reading ? "Reading file…" : "Upload a file instead"}
                </UploadButton>
                {uploaded && (
                  <Chip
                    size="small"
                    label={`Uploaded ${uploaded.name}`}
                    onDelete={busy ? undefined : () => setUploaded(null)}
                    deleteIcon={<Close aria-label="Remove uploaded file" />}
                  />
                )}
              </Stack>
              {fieldError("workflow") && (
                <Typography color="error" variant="caption">
                  {fieldError("workflow")}
                </Typography>
              )}
            </>
          )}
          {editing && (
            <TextField
              fullWidth
              label="Parent folder"
              value={root}
              onChange={(event) => {
                setFailure(null);
                setRoot(event.target.value);
              }}
              disabled={busy}
              error={!validRoot}
              helperText={validRoot ? undefined : "Use an absolute path, or start with ~ for your home folder."}
              slotProps={{ htmlInput: { spellCheck: false } }}
            />
          )}
          {editing && (
            <Box>
              <Button
                size="small"
                color="inherit"
                onClick={() => setBrowsing((open) => !open)}
                aria-expanded={browsing}
              >
                {browsing ? "Hide folders" : "Browse folders"}
              </Button>
            </Box>
          )}
          {editing && browsing && (
            <FolderBrowser
              start={root === state.suggested_directory ? "" : root.trim()}
              disabled={busy}
              onChoose={(path) => {
                setFailure(null);
                setRoot(path);
              }}
            />
          )}
          <Box>
            <Typography variant="body2" color="text.secondary">
              Project folder (created here)
            </Typography>
            <Stack direction="row" spacing={1} sx={{ alignItems: "center" }}>
              <FolderOutlined fontSize="small" />
              <Typography data-testid="project-folder" sx={{ ...mono, flex: 1, overflowWrap: "anywhere" }}>
                {directory}
              </Typography>
              <Button color="inherit" onClick={() => setEditing((open) => !open)}>
                {editing ? "Done" : "Change…"}
              </Button>
            </Stack>
            {fieldError("path") && (
              <Typography color="error" variant="caption">
                {fieldError("path")}
              </Typography>
            )}
          </Box>
          <Accordion disableGutters variant="outlined">
            <AccordionSummary expandIcon={<ExpandMore />}>Advanced</AccordionSummary>
            <AccordionDetails sx={{ display: "flex", flexDirection: "column", gap: 2 }}>
              <DefaultsFields
                count={String(parsedDefaults?.[sampleKey] ?? "")}
                seconds={String(parsedDefaults?.trellis_request_seconds ?? "")}
                limits={state.limits}
                disabled={busy || !parsedDefaults}
                onCount={(value) => setNumber(sampleKey, value)}
                onSeconds={(value) => setNumber("trellis_request_seconds", value)}
              />

              <TextField
                select
                label="Adapter"
                value={chosenAdapter}
                onChange={(event) => setAdapter(event.target.value)}
                disabled={busy || state.adapters.length === 0}
                fullWidth
                error={fieldError("adapter") !== undefined}
                helperText={
                  fieldError("adapter") ?? (state.adapters.length === 0 ? "No adapter is installed." : undefined)
                }
                slotProps={{ select: { native: true } }}
              >
                {state.adapters.map((listed) => (
                  <option key={listed} value={listed}>
                    {listed}
                  </option>
                ))}
              </TextField>
              <TextField
                label="Defaults (JSON)"
                value={defaultsText}
                onChange={(event) => setDefaults(event.target.value)}
                disabled={busy}
                fullWidth
                multiline
                minRows={2}
                error={parsedDefaults === null || fieldError("defaults") !== undefined}
                helperText={parsedDefaults === null ? "Not a valid JSON object." : fieldError("defaults")}
                slotProps={{ htmlInput: { spellCheck: false, style: mono } }}
              />
            </AccordionDetails>
          </Accordion>
          <Failure failure={failure} />
        </DialogContent>
        <DialogActions sx={{ px: 3, py: 2 }}>
          <Button color="inherit" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            variant="contained"
            disabled={busy || !canCreate}
            startIcon={busy ? <CircularProgress size={14} color="inherit" /> : undefined}
          >
            Create project
          </Button>
        </DialogActions>
      </Box>
    </Dialog>
  );
}

/** The first screen with no project open: reopen a recent project, open or create one. Importing a workflow follows in the workspace. */
export function Chooser({ state, act, busy }: StudioProps) {
  const recents = (state.recent_projects ?? []).filter((recent) => recent.available);
  const [view, setView] = useState<"grid" | "list">("grid");
  const [dialog, setDialog] = useState<"" | "open" | "create" | "create-workflow">("");
  const [menu, setMenu] = useState<{ anchor: HTMLElement; path: string } | null>(null);
  const [failure, setFailure] = useState<Failed | null>(null);
  const list = view === "list";

  const run = async (attempt: () => Promise<void>) => {
    setFailure(null);
    try {
      await attempt();
    } catch (error) {
      setFailure(message(error));
    }
  };

  return (
    <Box sx={{ height: viewportHeight, overflow: "auto", bgcolor: "background.default" }}>
      <Stack
        direction="row"
        spacing={1}
        sx={{ alignItems: "center", px: 3, height: 62, borderBottom: 1, borderColor: "divider" }}
      >
        <Box component="img" src="/trellis-mark.svg" alt="" sx={{ width: 26, height: 26 }} />
        <Typography variant="h6" component="h1">
          Trellis
        </Typography>
        <Box sx={{ flex: 1 }} />
        {state.service && state.agent ? (
          <Typography sx={quiet}>Loam ready · Studio configured</Typography>
        ) : (
          <>
            {!state.service && <Chip size="small" variant="outlined" color="warning" label="Loam service unavailable" />}
            {!state.agent && <Chip size="small" variant="outlined" label="Studio agent unavailable" />}
          </>
        )}
      </Stack>
      <Box sx={{ maxWidth: 1300, mx: "auto", px: "5vw", py: "clamp(48px, 12vh, 150px)" }}>
        <Stack direction="row" useFlexGap spacing={1.5} sx={{ alignItems: "center", flexWrap: "wrap", mb: 7 }}>
          <Typography variant="h2" component="h2" sx={{ flex: 1, fontSize: "clamp(34px, 4vw, 52px)", fontWeight: "bold" }}>
            Projects
          </Typography>
          <Button color="inherit" startIcon={<FolderOpen />} onClick={() => setDialog("open")}>
            Open folder…
          </Button>
          <Button variant="contained" startIcon={<Add />} onClick={() => setDialog("create")}>
            New project
          </Button>
        </Stack>
        {(state.errors.length > 0 || failure) && (
          <Stack spacing={2} sx={{ mb: 3 }}>
            {state.errors.map((error) => (
              <Alert key={error} severity="error">
                {error}
              </Alert>
            ))}
            <Failure failure={failure} />
          </Stack>
        )}
        {recents.length === 0 ? (
          <Stack spacing={2} sx={{ alignItems: "flex-start" }}>
            <Typography color="text.secondary">No recent projects</Typography>
            <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: "wrap" }}>
              <Button variant="contained" onClick={() => setDialog("create")}>
                Start empty
              </Button>
              <Button color="inherit" onClick={() => setDialog("create-workflow")}>
                Use a workflow
              </Button>
            </Stack>
          </Stack>
        ) : (
          <Stack direction="row" sx={{ alignItems: "center", mb: 2.5 }}>
            <Typography sx={{ flex: 1 }}>Recently opened</Typography>
            <ToggleButtonGroup
              size="small"
              exclusive
              value={view}
              onChange={(_event, next: "grid" | "list" | null) => next && setView(next)}
              aria-label="Project layout"
            >
              <ToggleButton value="grid" aria-label="grid view">
                <GridView fontSize="small" />
              </ToggleButton>
              <ToggleButton value="list" aria-label="list view">
                <ViewList fontSize="small" />
              </ToggleButton>
            </ToggleButtonGroup>
          </Stack>
        )}
        <Box
          component="ul"
          aria-label="Recent projects"
          sx={{
            listStyle: "none",
            m: 0,
            p: 0,
            display: "grid",
            gridTemplateColumns: list ? "1fr" : "repeat(auto-fit,minmax(min(100%,250px),1fr))",
            gap: list ? 1 : 3,
          }}
        >
          {recents.map((recent) => (
            <Box component="li" key={recent.path} sx={{ position: "relative", maxWidth: list ? undefined : 450 }}>
              <ButtonBase
                disabled={busy}
                onClick={() => void run(() => act("open_project", { path: recent.path }))}
                sx={{
                  width: "100%",
                  flexDirection: list ? "row" : "column",
                  gap: 1.5,
                  alignItems: list ? "center" : "start",
                  justifyContent: "start",
                  borderRadius: 1.5,
                  textAlign: "left",
                  "&:hover, &.Mui-focusVisible": { color: "primary.main" },
                }}
              >
                <Box
                  aria-hidden
                  sx={{
                    width: list ? 86 : "100%",
                    aspectRatio: "1.4",
                    borderRadius: "11px",
                    bgcolor: "background.paper",
                    display: "grid",
                    placeItems: "center",
                  }}
                >
                  <Typography variant="h3" component="span" color="text.secondary">
                    {recent.name.trim().charAt(0).toUpperCase()}
                  </Typography>
                </Box>
                <Box sx={{ pr: 5, minWidth: 0, maxWidth: "100%" }}>
                  <Typography noWrap variant="h6" component="div">
                    {recent.name}
                  </Typography>
                  {list && (
                    <Typography noWrap color="text.secondary" variant="body2">
                      {recent.path}
                    </Typography>
                  )}
                </Box>
              </ButtonBase>
              <IconButton
                aria-label={`Options for ${recent.name}`}
                disabled={busy}
                onClick={(event) => setMenu({ anchor: event.currentTarget, path: recent.path })}
                sx={{ position: "absolute", right: 0, bottom: list ? 12 : -2 }}
              >
                <MoreHoriz />
              </IconButton>
            </Box>
          ))}
        </Box>
      </Box>
      <Menu open={menu !== null} anchorEl={menu?.anchor} onClose={() => setMenu(null)}>
        <MenuItem
          onClick={() => {
            const target = menu?.path;
            setMenu(null);
            if (target !== undefined) void run(() => act("forget_recent", { path: target }));
          }}
        >
          Remove from Recents
        </MenuItem>
      </Menu>
      {dialog === "open" && <OpenDialog state={state} act={act} busy={busy} onClose={() => setDialog("")} />}
      {(dialog === "create" || dialog === "create-workflow") && (
        <CreateDialog
          state={state}
          act={act}
          busy={busy}
          initialStart={dialog === "create-workflow" ? "workflow" : "empty"}
          existing={recents.map((recent) => recent.path)}
          onClose={() => setDialog("")}
        />
      )}
    </Box>
  );
}

function DefaultsFields({
  count,
  seconds,
  limits,
  disabled,
  onCount,
  onSeconds,
}: {
  count: string;
  seconds: string;
  limits: StudioProps["state"]["limits"];
  disabled: boolean;
  onCount: (next: string) => void;
  onSeconds: (next: string) => void;
}) {
  const ceiling = asRecord(limits.ceilings).seconds;
  const standard = asRecord(limits.defaults).seconds;
  return (
    <>
      <TextField
        label="Samples per run"
        type="number"
        value={count}
        onChange={(event) => onCount(event.target.value)}
        disabled={disabled}
        placeholder="1"
        slotProps={{ htmlInput: { min: 1, step: 1 } }}
      />
      <TextField
        label="Request timeout (seconds)"
        type="number"
        value={seconds}
        onChange={(event) => onSeconds(event.target.value)}
        disabled={disabled}
        placeholder={String(standard ?? "")}
        helperText={typeof ceiling === "number" ? `Maximum ${ceiling} seconds` : undefined}
        slotProps={{ htmlInput: { min: 0.001, step: "any", max: typeof ceiling === "number" ? ceiling : undefined } }}
      />
    </>
  );
}

export function ProjectDefaults({
  state,
  act,
  busy,
  onClose,
}: Pick<StudioProps, "state" | "act" | "busy"> & { onClose: () => void }) {
  const limits = allowances(asRecord(state.limits), state.description?.limits);
  const defaults = state.project?.defaults;
  const [count, setCount] = useState(String(defaults?.count ?? defaults?.samples ?? 1));
  const [seconds, setSeconds] = useState(String(defaults?.trellis_request_seconds ?? ""));
  const [error, setError] = useState("");
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="xs">
      <Box
        component="form"
        onSubmit={async (event) => {
          event.preventDefault();
          try {
            await act("project_defaults", {
              count: Number(count || 1),
              seconds: seconds === "" ? null : Number(seconds),
            });
            onClose();
          } catch (failure) {
            setError(message(failure).text);
          }
        }}
      >
        <DialogTitle>Project settings · {state.project?.name}</DialogTitle>
        <DialogContent sx={{ display: "flex", flexDirection: "column", gap: 2, pt: 1 }}>
          <Typography variant="body2">{state.project?.adapter}</Typography>
          <DefaultsFields
            count={count}
            seconds={seconds}
            limits={state.limits}
            disabled={busy}
            onCount={setCount}
            onSeconds={setSeconds}
          />
          {limits.length > 0 && (
            <details>
              <summary>Service limits</summary>
              {limits.map((limit) => (
                <Typography key={limit} sx={quiet}>
                  {limit}
                </Typography>
              ))}
            </details>
          )}
          {error && <Alert severity="error">{error}</Alert>}
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 3 }}>
          <Button color="inherit" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="contained" disabled={busy} type="submit">
            Save defaults
          </Button>
        </DialogActions>
      </Box>
    </Dialog>
  );
}
