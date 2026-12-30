import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Dialog, DialogTitle, DialogContent, DialogActions,
  List,
  ListItem,
  ListItemButton,
  ListItemText,
  Tab,
  Tabs,
  TextField,
  Typography,
} from "@mui/material";
import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { parseExact, stringifyExact } from "./numbers";
import { fieldsOf, type FieldError, listDirectories, type StudioProps } from "./studio";
import { mono, quiet, viewportHeight } from "./theme";

type Choice = "create" | "open";

/** The last segment of a directory path: the name a new project starts with. */
const lastSegment = (directory: string) => directory.split("/").filter(Boolean).at(-1) ?? "";
const isPath = (directory: string) => directory.startsWith("/") || directory.startsWith("~");
const asRecord = (value: unknown): Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value) ? Object.fromEntries(Object.entries(value)) : {};

function message(error: unknown): { text: string; fields: FieldError[] } {
  return { text: error instanceof Error ? error.message : "The studio could not do that.", fields: fieldsOf(error) };
}

/** The defaults text as an object, or null while it is not a JSON object. */
function parseDefaults(text: string): Record<string, unknown> | null {
  try {
    const parsed: unknown = parseExact(text.trim() === "" ? "{}" : text,{largeIntegers:"raw"});
    return typeof parsed === "object" && parsed !== null && !Array.isArray(parsed) ? asRecord(parsed) : null;
  } catch {
    return null;
  }
}

/** The service allowances the operator works within, as the service reports them. */
function allowances(limits: Record<string, unknown>, adapter: unknown): string[] {
  const defaults = asRecord(limits.defaults);
  const ceilings = asRecord(limits.ceilings);
  const lines = Object.keys(ceilings).map((key) => `${key} ${String(defaults[key] ?? "")} (up to ${String(ceilings[key])})`);
  const capacity = Object.entries(asRecord(limits.capacity)).map(([key, value]) => `${key} ${String(value)}`);
  const own = Object.entries(asRecord(adapter)).map(([key, value]) => `${key} ${JSON.stringify(value)}`);
  return [...lines, ...capacity, ...own];
}

/** Browse local folders from the service, without a native dialog. */
function FolderBrowser({ start, onChoose, disabled }: { start: string; onChoose: (path: string) => void; disabled: boolean }) {
  const [path, setPath] = useState(start);
  const listing = useQuery({ queryKey: ["directories", path], queryFn: ({ signal }) => listDirectories(path, signal) });
  if (listing.isPending) return <CircularProgress size={18} aria-label="Loading folders" />;
  if (listing.isError) {
    return (
      <Alert severity="error" action={<Button color="inherit" size="small" onClick={() => setPath("")}>Start over</Button>}>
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
      <List dense aria-label={`Folders in ${here}`} sx={{ maxHeight: 220, overflow: "auto", py: 0 }}>
        {entries.length === 0 && <ListItem><ListItemText secondary="No folders here." /></ListItem>}
        {entries.map((entry) => (
          <ListItem key={entry.path} disablePadding secondaryAction={entry.project ? <Chip size="small" variant="outlined" label="Project" /> : undefined}>
            <ListItemButton onClick={() => setPath(entry.path)}>
              <ListItemText primary={entry.name} />
            </ListItemButton>
          </ListItem>
        ))}
      </List>
    </Box>
  );
}

/** The first screen with no project open: reopen a recent project, open or create one. Importing a workflow follows in the workspace. */
export function Chooser({ state, act, busy }: StudioProps) {
  const recents = state.recent_projects ?? [];
  const [choice, setChoice] = useState<Choice>(recents.length > 0 ? "open" : "create");
  const [directory, setDirectory] = useState(state.suggested_directory);
  const [browsing, setBrowsing] = useState(false);
  const [typedName, setTypedName] = useState<string | null>(null);
  const [adapter, setAdapter] = useState<string | null>(null);
  const [defaults, setDefaults] = useState<string | null>(null);
  const [failure, setFailure] = useState<ReturnType<typeof message> | null>(null);

  const name = typedName ?? lastSegment(directory);
  const chosenAdapter = adapter ?? state.adapters[0] ?? "";
  const defaultsText = defaults ?? stringifyExact(state.description?.defaults ?? {}, 2);
  const parsedDefaults = parseDefaults(defaultsText);
  const sampleKey = parsedDefaults && "samples" in parsedDefaults && !("count" in parsedDefaults) ? "samples" : "count";
  const fieldError = (field: string) => failure?.fields.find((entry) => entry.field === field || entry.field.endsWith(`.${field}`))?.message;
  const limits = allowances(asRecord(state.limits), state.description?.limits);
  const validPath = isPath(directory.trim());

  const setNumber = (key:string, text:string) => {
    if (!parsedDefaults) return;
    const next={...parsedDefaults};
    if (text==="") delete next[key];
    else next[key]=Number(text);
    setDefaults(stringifyExact(next,2));
  };

  const run = async (attempt: () => Promise<void>) => {
    setFailure(null);
    try {
      await attempt();
    } catch (error) {
      setFailure(message(error));
    }
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      if (choice === "open") {
        await act("open_project", { path: directory.trim() });
      } else if (parsedDefaults === null) {
        setFailure({ text: "Defaults must be a JSON object.", fields: [{ field: "defaults", message: "Not a valid JSON object." }] });
      } else {
        await act("create", { path: directory.trim(), name, adapter: chosenAdapter, defaults: parsedDefaults });
      }
    });
  };

  return (
    <Box sx={{ height: viewportHeight, overflow:"auto", display: "grid", alignItems:"safe center", justifyItems:"center", gridTemplateColumns:"minmax(0,1fr)", p: {xs:1,sm:3}, bgcolor: "background.default" }}>
      <Box
        component="form"
        onSubmit={submit}
        sx={{ width: 600, maxWidth: "100%", display: "flex", flexDirection: "column", gap: 2, p: 3, bgcolor: "background.paper", border: 1, borderColor: "divider", borderRadius: 1 }}
      >
        <Typography component="h1" sx={{ fontSize: 19, fontWeight: 650, letterSpacing: "-.01em" }}>
          Trellis
        </Typography>
        <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap" }}>
          <Chip size="small" variant="outlined" color={state.service ? "success" : "warning"} label={state.service ? "Loam service ready" : "Loam service unavailable"} />
          <Chip size="small" variant="outlined" color={state.agent ? "success" : "default"} label={state.agent ? "Studio agent ready" : "Studio agent unavailable"} />
        </Box>
        {state.errors.map((error) => (
          <Alert key={error} severity="error">
            {error}
          </Alert>
        ))}
        <Tabs value={choice} onChange={(_event, value: Choice) => { setChoice(value); setFailure(null); }} aria-label="Project choice">
          <Tab value="open" label="Open a project" />
          <Tab value="create" label="Create a project" />
        </Tabs>
        {choice === "open" && recents.length > 0 && (
          <List dense aria-label="Recent projects" sx={{ py: 0, border: 1, borderColor: "divider", borderRadius: 1 }}>
            {recents.map((recent) => (
              <ListItem
                key={recent.path}
                disablePadding
                secondaryAction={
                  <Button size="small" color="inherit" disabled={busy} aria-label={`Remove ${recent.name} from recent projects`} onClick={() => void run(() => act("forget_recent", { path: recent.path }))}>
                    Remove
                  </Button>
                }
              >
                <ListItemButton disabled={busy || !recent.available} onClick={() => void run(() => act("open_project", { path: recent.path }))}>
                  <ListItemText
                    primary={recent.name}
                    secondary={recent.available ? recent.path : `${recent.path} · no project found here`}
                    slotProps={{ secondary: { sx: { ...mono, overflowWrap: "anywhere", pr: 6 } } }}
                  />
                </ListItemButton>
              </ListItem>
            ))}
          </List>
        )}
        <TextField
          label={choice === "open" ? "Project directory" : "New project directory"}
          value={directory}
          onChange={(event) => setDirectory(event.target.value)}
          disabled={busy}
          size="small"
          fullWidth
          error={fieldError("path") !== undefined || (directory.trim() !== "" && !validPath)}
          helperText={fieldError("path") ?? (directory.trim() !== "" && !validPath ? "Use an absolute path, or start with ~ for your home folder." : undefined)}
          slotProps={{ htmlInput: { spellCheck: false } }}
        />
        <Box>
          <Button size="small" onClick={() => setBrowsing((open) => !open)} aria-expanded={browsing}>
            {browsing ? "Hide folders" : "Browse folders"}
          </Button>
        </Box>
        {browsing && (
          <FolderBrowser start={directory===state.suggested_directory ? "" : directory.startsWith("/") ? directory : ""} disabled={busy} onChoose={setDirectory} />
        )}
        {choice === "create" && (
          <>
            <TextField label="Project name" value={name} onChange={(event) => setTypedName(event.target.value)} disabled={busy} size="small" fullWidth error={fieldError("name") !== undefined} helperText={fieldError("name")} />
            <DefaultsFields count={String(parsedDefaults?.[sampleKey] ?? "")}
              seconds={String(parsedDefaults?.trellis_request_seconds ?? "")}
              limits={state.limits} disabled={busy || !parsedDefaults}
              onCount={value=>setNumber(sampleKey,value)}
              onSeconds={value=>setNumber("trellis_request_seconds",value)}/>
            {limits.length > 0 && <Typography sx={quiet}>Service and adapter allowances: {limits.join(" · ")}</Typography>}
            <Accordion disableGutters variant="outlined">
              <AccordionSummary>Advanced</AccordionSummary>
              <AccordionDetails sx={{ display: "flex", flexDirection: "column", gap: 2 }}>
                <TextField
                  select
                  label="Adapter"
                  value={chosenAdapter}
                  onChange={(event) => setAdapter(event.target.value)}
                  disabled={busy || state.adapters.length === 0}
                  size="small"
                  fullWidth
                  error={fieldError("adapter") !== undefined}
                  helperText={fieldError("adapter") ?? (state.adapters.length === 0 ? "No adapter is installed." : undefined)}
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
                  size="small"
                  fullWidth
                  multiline
                  minRows={2}
                  error={parsedDefaults === null || fieldError("defaults") !== undefined}
                  helperText={parsedDefaults === null ? "Not a valid JSON object." : fieldError("defaults") ?? "Every key is kept. Adapter declarations are checked on creation."}
                  slotProps={{ htmlInput: { spellCheck: false, style: mono } }}
                />
              </AccordionDetails>
            </Accordion>
          </>
        )}
        <Typography sx={quiet}>
          {choice === "create"
            ? `Creates the empty project “${name}” in ${directory.trim() || "the directory above"}, with its records and ComfyUI folders inside it. Import or describe a workflow from the workspace afterwards.`
            : `Opens the project in ${directory.trim() || "the directory above"}. Its saved history appears at once and its own ComfyUI starts alongside.`}{" "}
          Nothing runs until you approve a request.
        </Typography>
        {failure && (
          <Alert severity="error">
            {failure.text}
            {failure.fields.length > 0 && (
              <Box component="ul" sx={{ m: 0, pl: 2.5 }}>
                {failure.fields.map((entry) => (
                  <li key={`${entry.field}-${entry.message}`}>{`${entry.field}: ${entry.message}`}</li>
                ))}
              </Box>
            )}
          </Alert>
        )}
        <Button
          type="submit"
          variant="contained"
          disabled={busy || !validPath || (choice === "create" && (name.trim() === "" || chosenAdapter === "" || parsedDefaults === null))}
          startIcon={busy ? <CircularProgress size={14} color="inherit" /> : undefined}
          sx={{ alignSelf: "flex-start" }}
        >
          {choice === "create" ? "Create project" : "Open project"}
        </Button>
      </Box>
    </Box>
  );
}

function DefaultsFields({count,seconds,limits,disabled,onCount,onSeconds}:{
  count:string; seconds:string; limits:StudioProps["state"]["limits"]; disabled:boolean;
  onCount:(next:string)=>void; onSeconds:(next:string)=>void;
}) {
  const ceiling=asRecord(limits.ceilings).seconds;
  const standard=asRecord(limits.defaults).seconds;
  return <>
    <TextField label="Samples per run" type="number" value={count}
      onChange={event=>onCount(event.target.value)} disabled={disabled}
      helperText="New drafts use this sample count. Blank uses 1."
      slotProps={{htmlInput:{min:1,step:1}}}/>
    <TextField label="Request timeout (seconds)" type="number" value={seconds}
      onChange={event=>onSeconds(event.target.value)} disabled={disabled}
      helperText={`Applies to new changes and repeat runs. Blank uses the service default${standard ? " ("+standard+" s)" : ""}.${ceiling?" Maximum "+ceiling+" s.":""}`}
      slotProps={{htmlInput:{min:0.001, step:"any",max:typeof ceiling==="number" ? ceiling : undefined}}}/>
  </>;
}

export function ProjectDefaults({state, act, busy, onClose}: Pick<StudioProps,"state"|"act"|"busy"> & {onClose:()=>void}) {
  const defaults=state.project?.defaults;
  const [count,setCount]=useState(String(defaults?.count ?? defaults?.samples ?? 1));
  const [seconds,setSeconds]=useState(String(defaults?.trellis_request_seconds ?? ""));
  const [error,setError]=useState("");
  return <Dialog open onClose={onClose} fullWidth maxWidth="xs">
    <Box component="form" onSubmit={async(event)=>{
      event.preventDefault();
      try {
        await act("project_defaults",{count:Number(count||1),seconds:seconds==="" ? null : Number(seconds)});
        onClose();
      } catch (failure) { setError(message(failure).text); }
    }}>
      <DialogTitle>Project defaults · {state.project?.name}</DialogTitle>
      <DialogContent sx={{display:"flex", flexDirection:"column", gap:2}}>
        <Typography variant="body2">Existing drafts and Retry keep their reviewed settings.</Typography>
        <DefaultsFields count={count} seconds={seconds} limits={state.limits} disabled={busy} onCount={setCount} onSeconds={setSeconds}/>
        {error&&<Alert severity="error">{error}</Alert>}
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="contained" disabled={busy} type="submit">Save defaults</Button></DialogActions>
    </Box>
  </Dialog>;
}
