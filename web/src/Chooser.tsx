import { Alert, Box, Button, Chip, CircularProgress, Tab, Tabs, TextField, Typography } from "@mui/material";
import { type FormEvent, useState } from "react";
import type { StudioProps } from "./studio";
import { mono, quiet, sectionLabel, viewportHeight } from "./theme";

type Choice = "create" | "open";

const SETTINGS = [
  { key: "comfyui_url", label: "ComfyUI URL", placeholder: "http://127.0.0.1:8188" },
  { key: "workflows_dir", label: "Workflows directory", placeholder: "Where ComfyUI saves workflows" },
  { key: "input_dir", label: "Input directory", placeholder: "ComfyUI input folder" },
  { key: "output_dir", label: "Output directory", placeholder: "ComfyUI output folder" },
] as const;

/** The last segment of a directory path: the name a new project starts with. */
const lastSegment = (directory: string) => directory.split("/").filter(Boolean).at(-1) ?? "";

function message(error: unknown): { text: string; fields: { field: string; message: string }[] } {
  const fields: { field: string; message: string }[] = (error as { fields?: { field: string; message: string }[] } | null)?.fields ?? [];
  return { text: error instanceof Error ? error.message : "The studio could not do that.", fields };
}

/** The first screen with no project open: create an empty project or reopen one. Importing a workflow follows in the workspace. */
export function Chooser({ state, act, busy }: StudioProps) {
  const [choice, setChoice] = useState<Choice>("create");
  const [directory, setDirectory] = useState(state.suggested_directory);
  const [typedName, setTypedName] = useState<string | null>(null);
  const [adapter, setAdapter] = useState<string | null>(null);
  const [settings, setSettings] = useState<Record<string, string>>({});
  const [defaults, setDefaults] = useState<string | null>(null);
  const [failure, setFailure] = useState<ReturnType<typeof message> | null>(null);
  const [pending, setPending] = useState(false);

  const name = typedName ?? lastSegment(directory);
  const chosenAdapter = adapter ?? state.adapters[0] ?? "";
  const defaultsText = defaults ?? JSON.stringify(state.description?.defaults ?? {}, null, 2);
  const working = pending || busy;
  const fieldError = (field: string) => failure?.fields.find((entry) => entry.field === field || entry.field.endsWith(`.${field}`))?.message;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setFailure(null);
    setPending(true);
    try {
      if (choice === "open") {
        await act("open_project", { path: directory });
      } else {
        let parsed: unknown;
        try {
          parsed = JSON.parse(defaultsText.trim() === "" ? "{}" : defaultsText);
        } catch {
          setFailure({ text: "Defaults must be valid JSON.", fields: [{ field: "defaults", message: "Not valid JSON." }] });
          return;
        }
        if(!parsed || typeof parsed!=="object"||Array.isArray(parsed)){
          setFailure({text:"Defaults must be a JSON object.",fields:[]});
          return;
        }
        const given = Object.fromEntries(Object.entries(settings).filter(([, value]) => value.trim() !== ""));
        await act("create", { path: directory, name, adapter: chosenAdapter, settings: given, defaults: {...parsed} });
      }
    } catch (error) {
      setFailure(message(error));
    } finally {
      setPending(false);
    }
  };

  const limits = Object.entries(state.limits ?? {});
  return (
    <Box sx={{ minHeight: viewportHeight, display: "grid", placeItems: "center", p: 3, bgcolor: "#101114" }}>
      <Box
        component="form"
        onSubmit={(event: FormEvent) => void submit(event)}
        sx={{ width: 560, maxWidth: "100%", display: "flex", flexDirection: "column", gap: 2, p: 3, bgcolor: "background.paper", border: 1, borderColor: "divider", borderRadius: "10px" }}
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
          <Tab value="create" label="Create a project" />
          <Tab value="open" label="Open a project" />
        </Tabs>
        <TextField
          label="Project directory"
          value={directory}
          onChange={(event) => setDirectory(event.target.value)}
          disabled={working}
          size="small"
          fullWidth
          error={fieldError("path") !== undefined}
          helperText={fieldError("path")}
          slotProps={{ htmlInput: { spellCheck: false } }}
        />
        {choice === "create" && (
          <>
            <TextField label="Project name" value={name} onChange={(event) => setTypedName(event.target.value)} disabled={working} size="small" fullWidth error={fieldError("name") !== undefined} helperText={fieldError("name")} />
            <TextField
              select
              label="Adapter"
              value={chosenAdapter}
              onChange={(event) => setAdapter(event.target.value)}
              disabled={working || state.adapters.length === 0}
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
            <Typography sx={sectionLabel}>Settings</Typography>
            {SETTINGS.map(({ key, label, placeholder }) => (
              <TextField
                key={key}
                label={label}
                placeholder={placeholder}
                value={settings[key] ?? ""}
                onChange={(event) => setSettings({ ...settings, [key]: event.target.value })}
                disabled={working}
                size="small"
                fullWidth
                error={fieldError(key) !== undefined}
                helperText={fieldError(key)}
                slotProps={{ htmlInput: { spellCheck: false } }}
              />
            ))}
            <TextField
              label="Defaults (JSON)"
              value={defaultsText}
              onChange={(event) => setDefaults(event.target.value)}
              disabled={working}
              size="small"
              fullWidth
              multiline
              minRows={2}
              error={fieldError("defaults") !== undefined}
              helperText={fieldError("defaults") ?? "For example the number of samples per run. Adapter declarations are checked on creation."}
              slotProps={{ htmlInput: { spellCheck: false, style: mono } }}
            />
            {limits.length > 0 && (
              <Typography sx={quiet}>
                Limits: {limits.map(([key, value]) => `${key} ${typeof value === "object" ? JSON.stringify(value) : String(value)}`).join(" · ")}
              </Typography>
            )}
            <Typography sx={quiet}>The project starts empty. Import an existing workflow from the workspace afterwards.</Typography>
          </>
        )}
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
          disabled={working || directory.trim() === "" || (choice === "create" && (name.trim() === "" || chosenAdapter === ""))}
          startIcon={working ? <CircularProgress size={14} color="inherit" /> : undefined}
          sx={{ alignSelf: "flex-start" }}
        >
          {choice === "create" ? "Create project" : "Open project"}
        </Button>
      </Box>
    </Box>
  );
}
