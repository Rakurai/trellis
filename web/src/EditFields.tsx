import { useAssignable, checkAssignment } from "./media";
import { ImportInput } from "./ImportInput";
import { ProjectFiles } from "./ProjectFiles";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Box, Button, IconButton, MenuItem, TextField, Typography } from "@mui/material";
import { type FieldError, type Json, useFileUrl, upload } from "./studio";
import { usePictures } from "./Pictures";
import { mediaKind, sourceKey, type Picture } from "./pictureData";
import { parseExact, stringifyExact } from "./numbers";
import { mono, quiet, sectionLabel } from "./theme";

export type { FieldError };

/** Messages whose field is the prefix or lies under it. */
export function messagesFor(errors: FieldError[], prefix: string): string[] {
  return errors.filter((each) => each.field === prefix || each.field.startsWith(`${prefix}.`) || each.field.startsWith(`${prefix}[`)).map((each) => each.message);
}

/** TextField props showing the errors under a field prefix. */
export function problem(errors: FieldError[], prefix: string) {
  const found = messagesFor(errors, prefix);
  return { "data-field":prefix, error: found.length > 0, helperText: found.length > 0 ? found.join(" ") : undefined };
}

export function Section({ title, children, note, field, summary }: { field?:string; summary?:string; title: string; children: React.ReactNode; note?: string }) {
  return (
    <Box component="section" data-field={field} aria-label={title} sx={{ display: "flex", flexDirection: "column", gap: 1.25 }}>
      {summary ? <Box component="details" open>
        <Box component="summary" sx={{...sectionLabel,cursor:"pointer"}}>{title} · {summary}</Box>
        <Box sx={{display:"flex",flexDirection:"column",gap:1.25,mt:1}}>
          {note && <Typography sx={quiet}>{note}</Typography>}
          {children}
        </Box>
      </Box> : <>
        <Typography sx={sectionLabel}>{title}</Typography>
        {note && <Typography sx={quiet}>{note}</Typography>}
        {children}
      </>}
    </Box>
  );
}

export const asRecord = (value: unknown): Json => (value !== null && typeof value === "object" && !Array.isArray(value) ? (value as Json) : {});
export const asList = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);
export const str = (value: unknown): string => (typeof value === "string" ? value : "");

const PATCH_EXAMPLE = '[\n  {"op": "replace", "path": "/3/inputs/steps", "value": 30}\n]';
const patchText = (edits: unknown): string => (Array.isArray(edits) && edits.length > 0 ? stringifyExact(edits, 2) : "");

async function readArtifact(artifact: string, signal: AbortSignal): Promise<string> {
  const response = await fetch(artifact, { signal });
  if (!response.ok) throw new Error(`Not available (${response.status}).`);
  return response.text();
}

/** Ordered JSON Patch array against the workflow artifact. The parent's artifact is read only once its panel is opened, and a failed read is retried on request. */
export function PatchEditor({ edits, artifact, project, disabled, errors, onChange, onInvalid }: { edits: unknown; artifact: string | null; project: string | undefined; disabled: boolean; errors: FieldError[]; onChange: (edits: unknown[]) => void; onInvalid: (invalid: boolean) => void }) {
  const fileUrl = useFileUrl();
  const [text, setText] = useState(() => patchText(edits));
  const [parseError, setParseError] = useState<string | null>(null);
  const [opened, setOpened] = useState(false);
  const shown = useRef(text);
  const parent = useQuery({
    queryKey: ["parent-artifact", project ?? null, artifact],
    queryFn: ({ signal }) => readArtifact(fileUrl(artifact ?? ""), signal),
    enabled: opened && artifact !== null,
    retry: false,
    retryOnMount: false,
    networkMode: "always",
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
  // Adopt edits that changed elsewhere; text typed here that the draft already holds is left alone.
  useEffect(() => {
    const incoming = patchText(edits);
    if (incoming === shown.current) return;
    shown.current = incoming;
    setText(incoming);
    setParseError(null);
    onInvalid(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [edits]);
  const change = (next: string) => {
    setText(next);
    if (next.trim() === "") {
      shown.current = "";
      setParseError(null);
      onInvalid(false);
      onChange([]);
      return;
    }
    try {
      const parsed = parseExact(next,{largeIntegers:"raw"});
      if (!Array.isArray(parsed)) throw new Error("A JSON Patch is an array of operations.");
      shown.current = patchText(parsed);
      setParseError(null);
      onInvalid(false);
      onChange(parsed);
    } catch (error) {
      setParseError(error instanceof Error ? error.message : "Not valid JSON.");
      onInvalid(true);
    }
  };
  const discard = () => {
    const kept = patchText(edits);
    shown.current = kept;
    setText(kept);
    setParseError(null);
    onInvalid(false);
  };
  return (
    <Section field="source.edits" title="Edits" note="An ordered RFC 6902 JSON Patch applied to the parent workflow (API JSON).">
      <TextField
        label="JSON Patch"
        multiline
        minRows={6}
        value={text}
        disabled={disabled}
        placeholder={PATCH_EXAMPLE}
        onChange={(event) => change(event.target.value)}
        error={parseError !== null || messagesFor(errors, "source.edits").length > 0}
        helperText={parseError ?? (messagesFor(errors, "source.edits").join(" ") || "Example: replace one widget value.")}
        slotProps={{ htmlInput: { style: { ...mono } } }}
      />
      {parseError !== null && (
        <Box sx={{ display: "flex", gap: 1, alignItems: "center" }}>
          <Typography sx={quiet}>Correct the patch or discard it before changing the source.</Typography>
          <Button size="small" color="inherit" disabled={disabled} onClick={discard}>
            Discard invalid patch
          </Button>
        </Box>
      )}
      <Typography sx={{ ...quiet, ...mono, whiteSpace: "pre" }}>{PATCH_EXAMPLE}</Typography>
      {artifact !== null ? (
        <Box component="details" onToggle={(event: React.SyntheticEvent<HTMLDetailsElement>) => setOpened(event.currentTarget.open)}>
          <Box component="summary" sx={{ cursor: "pointer", ...quiet }}>
            Parent workflow
          </Box>
          {parent.isError ? (
            <Box sx={{ display: "flex", gap: 1, alignItems: "center" }}>
              <Typography sx={quiet}>{`The parent's workflow text is not available. ${parent.error.message}`}</Typography>
              <Button size="small" color="inherit" disabled={parent.isFetching} onClick={() => void parent.refetch()}>
                Retry
              </Button>
            </Box>
          ) : parent.data === undefined ? (
            <Typography sx={quiet}>Loading…</Typography>
          ) : (
            <Box component="pre" sx={{ ...mono, m: 0, mt: 1, p: 1, maxHeight: 320, overflow: "auto", bgcolor: "background.default", borderRadius: 1 }}>
              {parent.data}
            </Box>
          )}
        </Box>
      ) : (
        <Typography sx={quiet}>The parent's workflow text is not available.</Typography>
      )}
    </Section>
  );
}

export const refPaths = (value: unknown): string[] => (Array.isArray(value) ? value : value === undefined || value === null ? [] : [value]).map((each) => str(asRecord(each).path));

const BLANK_PATH = "Give a path or upload a file.";

/** Bindings that would be approved with an empty path. */
export function blankInputs(inputs: Json, prefix: string): FieldError[] {
  return Object.keys(inputs)
    .filter((key) => refPaths(inputs[key]).some((path) => path.trim() === ""))
    .map((key) => ({ field: `${prefix}.${key}`, message: BLANK_PATH }));
}

/** The map with one input's paths replaced; no paths removes it. */
export function withPaths(inputs: Json, key: string, paths: string[]): Json {
  const next = { ...inputs };
  if (paths.length === 0) delete next[key];
  else {
    const refs = paths.map((path) => ({ location: path.startsWith("/") ? "external" : "project", path }));
    next[key] = refs.length === 1 ? refs[0] : refs;
  }
  return next;
}

export function inputName(filename: string, inputs: Json) {
  const base = filename.replace(/\.[^.]+$/, "").trim().replace(/[^a-zA-Z0-9_-]+/g, "_") || "input";
  let name = base;
  for (let n=2; name in inputs; n++) name = base+"_"+n;
  return name;
}

export type MediaKind = "image" | "video";

/** A selected picture that can be bound by its project path: a recorded output or a reference, never a workspace preview. */
function eligiblePictures(selected: Picture[], kind?: MediaKind): Picture[] {
  return selected.filter((picture) => {
    if (picture.kind !== "output" && picture.kind !== "reference") return false;
    const actual = mediaKind(picture.path, picture.media_type);
    return actual !== "unknown" && (!kind || actual === kind);
  });
}

/** Offer the current selection explicitly. Choosing one assigns its existing path and never copies the file. */
export function UseSelected({ kind, label = "Use as input", disabled, onUse }: { kind?: MediaKind; label?: string; disabled: boolean; onUse: (path: string) => void }) {
  const { selected } = usePictures();
  const choices = useAssignable(eligiblePictures(selected, kind));
  if (choices.length === 0) return null;
  return (
    <TextField
      select
      label={label}
      size="small"
      sx={{ minWidth: 160 }}
      disabled={disabled}
      value=""
      onChange={(event) => onUse(event.target.value)}
    >
      {choices.map((picture) => <MenuItem key={sourceKey(picture)} value={picture.path}>{picture.label}</MenuItem>)}
    </TextField>
  );
}

/** Named inputs, each an ordered list of path references; files can be uploaded or typed as absolute paths. An upload lands on the latest map when it finishes, unless its input, editor or project has gone. */
export function InputsEditor({ revision, title, note, inputs, hidden = [], project, disabled, errors, prefix, onAssignment, onChange }: { onAssignment?: (name: string, error?: string) => void; revision?: number; title: string; note?: string; inputs: Json; hidden?: string[]; project: string | undefined; disabled: boolean; errors: FieldError[]; prefix: string; onChange: (inputs: Json) => void }) {
  const fileUrl = useFileUrl();
  const [name, setName] = useState("");
  const [failure, setFailure] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const target = useRef<string>("");
  const latest = useRef({ inputs, project, onChange, revision });
  const mounted = useRef(false);
  // Each present input has an identity that ends when it is removed, so a re-added name is a different target.
  const live = useRef(new Map<string, symbol>());
  useLayoutEffect(() => {
    latest.current = { inputs, project, onChange, revision };
    for (const key of live.current.keys()) if (!(key in inputs)) live.current.delete(key);
    for (const key of Object.keys(inputs)) if (!live.current.has(key)) live.current.set(key, Symbol(key));
  }, [inputs, project, onChange, revision]);
  useLayoutEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  // Inputs another editor owns stay in the map but are listed only there.
  const names = Object.keys(inputs).filter((key) => !hidden.includes(key));
  const commit = (next: Json) => {
    for (const key of Object.keys(latest.current.inputs)) {
      if (latest.current.inputs[key] !== next[key]) onAssignment?.(key);
    }
    latest.current = { ...latest.current, inputs: next };
    latest.current.onChange(next);
  };
  const setPaths = (key: string, paths: string[]) => commit(withPaths(inputs, key, paths));
  const choose = (key: string) => {
    target.current = key;
    picker.current?.click();
  };
  const attach = (file: {name:string;path:string}) => {
    const current = latest.current.inputs;
    commit(withPaths(current,inputName(file.name,current),[file.path]));
  };
  const receive = async (file: File) => {
    const key = target.current;
    const identity = live.current.get(key);
    const selected = latest.current.project;
    setFailure(null);
    try {
      const uploaded = await upload(file, selected);
      const now = latest.current;
      if (!mounted.current || now.project !== selected || now.revision !== revision) return;
      checkAssignment(uploaded.media);
      if (!key) return attach(uploaded);
      if (identity === undefined || live.current.get(key) !== identity || !(key in now.inputs)) return;
      commit(withPaths(now.inputs, key, [...refPaths(now.inputs[key]).filter(Boolean), uploaded.path]));
    } catch (error) {
      if (!mounted.current || latest.current.project !== selected || live.current.get(key) !== identity) return;
      const reason = error instanceof Error ? error.message : "Upload failed.";
      if (key && onAssignment) onAssignment(key, reason);
      else setFailure(reason);
    }
  };
  const orphans = messagesFor(errors, prefix).filter((message) => !names.some((key) => messagesFor(errors, `${prefix}.${key}`).includes(message)));
  return (
    <Section field={prefix} title={title} note={names.length ? note : undefined} summary={names.join(", ")}>
      <input
        ref={picker}
        type="file"
        hidden
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file) void receive(file);
        }}
      />
      <Box sx={{display:"flex",gap:1}}>
        <Button size="small" variant="outlined" disabled={disabled} onClick={()=>choose("")}>Attach file</Button>
        <ProjectFiles project={project} disabled={disabled} choose={attach}/>
        <UseSelected label="Use selection as new input" disabled={disabled} onUse={(path) => attach({ name: path.split("/").at(-1) ?? path, path })} />
      </Box>
      {names.map((key) => {
        const paths = refPaths(inputs[key]);
        return (
          <Box key={key} data-field={prefix+"."+key} sx={{ display: "flex", flexDirection: "column", gap: 0.75, p: 1, border: 1, borderColor: "divider", borderRadius: 1 }}>
            <TextField size="small" label={"Name of "+key} defaultValue={key} disabled={disabled}
              onBlur={e=>{
                const next=e.target.value.trim();
                if(next===key) return;
                if(!next || next in inputs){
                  e.target.value=key;
                  setFailure("Choose a unique, non-empty input name.");
                  return;
                }
                const renamed={...inputs,[next]:inputs[key]};
                delete renamed[key];
                setFailure(null);
                commit(renamed);
              }} />
            {paths.map((path, at) => (
              <Box key={at} sx={{ display: "flex", gap: 1, alignItems: "center" }}>
                <TextField size="small" fullWidth slotProps={{htmlInput:{"aria-label":`Path ${at+1} for ${key}`}}} value={path} disabled={disabled} onChange={(event) => setPaths(key, paths.map((p, i) => (i === at ? event.target.value : p)))} />
                {path && (
                  <Button size="small" color="inherit" href={fileUrl(path)} target="_blank">
                    Preview
                  </Button>
                )}
                <ImportInput key={JSON.stringify([project, key, path, disabled, revision])} project={project} path={path} disabled={disabled}
                  onError={onAssignment ? error => onAssignment(key, error.message) : undefined}
                  choose={(imported) => setPaths(key, paths.map((p, i) => i === at ? imported : p))} />
                <IconButton size="small" aria-label={`Remove path ${at+1} from ${key}`} disabled={disabled} onClick={() => setPaths(key, paths.filter((_, i) => i !== at))}>
                  ×
                </IconButton>
              </Box>
            ))}
            {messagesFor(errors, `${prefix}.${key}`).map((message) => (
              <Typography key={message} color="error" variant="caption">
                {message}
              </Typography>
            ))}
            <Box sx={{ display: "flex", flexWrap:"wrap", gap: 1 }}>
              <Button size="small" color="inherit" variant="outlined" disabled={disabled} onClick={() => setPaths(key, [...paths, ""])}>
                Add path
              </Button>
              <Button size="small" color="inherit" variant="outlined" disabled={disabled} onClick={() => choose(key)}>
                Upload file
              </Button>
              <UseSelected label={`Use as input for ${key}`} disabled={disabled} onUse={(path) => setPaths(key, [...paths.filter(Boolean), path])} />
              <Button size="small" color="inherit" disabled={disabled} onClick={() => setPaths(key, [])}>
                Remove input
              </Button>
            </Box>
          </Box>
        );
      })}
      <Box component="details">
        <Box component="summary" sx={{cursor:"pointer"}}>Enter a path manually</Box>
        <Box sx={{ display: "flex", gap: 1, mt:1 }}>
        <TextField size="small" label="Input name" value={name} disabled={disabled} onChange={(event) => setName(event.target.value)} />
        <Button
          variant="outlined"
          color="inherit"
          disabled={disabled || name.trim() === "" || name.trim() in inputs}
          onClick={() => {
            commit({ ...inputs, [name.trim()]: [{ location: "external", path: "" }] });
            setName("");
          }}
        >
          Add input
        </Button>
        </Box>
      </Box>
      {failure && (
        <Typography color="error" variant="caption">
          {failure}
        </Typography>
      )}
      {orphans.length > 0 && (
        <Typography color="error" variant="caption">
          {orphans.join(" ")}
        </Typography>
      )}
    </Section>
  );
}
