import { useEffect, useRef, useState } from "react";
import { Box, Button, IconButton, TextField, Typography } from "@mui/material";
import { type Json, fileUrl, upload } from "./studio";
import { parseExact, stringifyExact } from "./numbers";
import { mono, quiet, sectionLabel } from "./theme";

export type FieldError = { field: string; message: string };

/** Messages whose field is the prefix or lies under it. */
export function messagesFor(errors: FieldError[], prefix: string): string[] {
  return errors.filter((each) => each.field === prefix || each.field.startsWith(`${prefix}.`) || each.field.startsWith(`${prefix}[`)).map((each) => each.message);
}

/** TextField props showing the errors under a field prefix. */
export function problem(errors: FieldError[], prefix: string) {
  const found = messagesFor(errors, prefix);
  return { error: found.length > 0, helperText: found.length > 0 ? found.join(" ") : undefined };
}

export function Section({ title, children, note }: { title: string; children: React.ReactNode; note?: string }) {
  return (
    <Box component="section" aria-label={title} sx={{ display: "flex", flexDirection: "column", gap: 1.25 }}>
      <Typography sx={sectionLabel}>{title}</Typography>
      {note && <Typography sx={quiet}>{note}</Typography>}
      {children}
    </Box>
  );
}

export const asRecord = (value: unknown): Json => (value !== null && typeof value === "object" && !Array.isArray(value) ? (value as Json) : {});
export const asList = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);
export const str = (value: unknown): string => (typeof value === "string" ? value : "");

const PATCH_EXAMPLE = '[\n  {"op": "replace", "path": "/3/inputs/steps", "value": 30}\n]';
const patchText = (edits: unknown): string => (Array.isArray(edits) && edits.length > 0 ? stringifyExact(edits, 2) : "");

/** Ordered JSON Patch array against the workflow artifact. The parent's artifact is fetched only when its panel is opened. */
export function PatchEditor({ edits, artifact, disabled, errors, onChange, onInvalid }: { edits: unknown; artifact: string | null; disabled: boolean; errors: FieldError[]; onChange: (edits: unknown[]) => void; onInvalid: (invalid: boolean) => void }) {
  const [text, setText] = useState(() => patchText(edits));
  const [parseError, setParseError] = useState<string | null>(null);
  const [parent, setParent] = useState<{ artifact: string; text: string | null } | null>(null);
  const shown = useRef(text);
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
  const load = () => {
    if (artifact === null || parent?.artifact === artifact) return;
    void fetch(fileUrl(artifact))
      .then((response) => {
        if (!response.ok) throw new Error(`Not available (${response.status}).`);
        return response.text();
      })
      .then((body) => setParent({ artifact, text: body }))
      .catch(() => setParent({ artifact, text: null }));
  };
  const loaded = parent !== null && parent.artifact === artifact ? parent : null;
  return (
    <Section title="Edits" note="An ordered RFC 6902 JSON Patch applied to the parent workflow (API JSON).">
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
      <Typography sx={{ ...quiet, ...mono, whiteSpace: "pre" }}>{PATCH_EXAMPLE}</Typography>
      {artifact !== null ? (
        <Box component="details" onToggle={(event: React.SyntheticEvent<HTMLDetailsElement>) => event.currentTarget.open && load()}>
          <Box component="summary" sx={{ cursor: "pointer", ...quiet }}>
            Parent workflow
          </Box>
          {loaded === null ? (
            <Typography sx={quiet}>Loading…</Typography>
          ) : loaded.text === null ? (
            <Typography sx={quiet}>The parent's workflow text is not available.</Typography>
          ) : (
            <Box component="pre" sx={{ ...mono, m: 0, mt: 1, p: 1, maxHeight: 320, overflow: "auto", bgcolor: "background.default", borderRadius: 1 }}>
              {loaded.text}
            </Box>
          )}
        </Box>
      ) : (
        <Typography sx={quiet}>The parent's workflow text is not available.</Typography>
      )}
    </Section>
  );
}

const refPaths = (value: unknown): string[] => (Array.isArray(value) ? value : value === undefined || value === null ? [] : [value]).map((each) => str(asRecord(each).path));

const BLANK_PATH = "Give a path or upload a file.";

/** Bindings that would be approved with an empty path. */
export function blankInputs(inputs: Json, prefix: string): FieldError[] {
  return Object.keys(inputs)
    .filter((key) => refPaths(inputs[key]).some((path) => path.trim() === ""))
    .map((key) => ({ field: `${prefix}.${key}`, message: BLANK_PATH }));
}

/** Named inputs, each an ordered list of path references; files can be uploaded or typed as absolute paths. */
export function InputsEditor({ title, note, inputs, disabled, errors, prefix, onChange }: { title: string; note?: string; inputs: Json; disabled: boolean; errors: FieldError[]; prefix: string; onChange: (inputs: Json) => void }) {
  const [name, setName] = useState("");
  const [failure, setFailure] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const target = useRef<string>("");
  const names = Object.keys(inputs);
  const setPaths = (key: string, paths: string[]) => {
    const next = { ...inputs };
    if (paths.length === 0) delete next[key];
    else {
      const refs = paths.map((path) => ({ location: path.startsWith("/") ? "external" : "project", path }));
      next[key] = refs.length === 1 ? refs[0] : refs;
    }
    onChange(next);
  };
  const choose = (key: string) => {
    target.current = key;
    picker.current?.click();
  };
  const orphans = messagesFor(errors, prefix).filter((message) => !names.some((key) => messagesFor(errors, `${prefix}.${key}`).includes(message)));
  return (
    <Section title={title} note={note}>
      <input
        ref={picker}
        type="file"
        hidden
        onChange={async (event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (!file) return;
          try {
            setFailure(null);
            const uploaded = await upload(file);
            setPaths(target.current, [...refPaths(inputs[target.current]).filter(Boolean), uploaded.path]);
          } catch (error) {
            setFailure(error instanceof Error ? error.message : "Upload failed.");
          }
        }}
      />
      {names.length === 0 && <Typography sx={quiet}>None.</Typography>}
      {names.map((key) => {
        const paths = refPaths(inputs[key]);
        return (
          <Box key={key} sx={{ display: "flex", flexDirection: "column", gap: 0.75, p: 1, border: 1, borderColor: "divider", borderRadius: 1 }}>
            <Typography sx={{ fontWeight: 600 }}>{key}</Typography>
            {paths.map((path, at) => (
              <Box key={at} sx={{ display: "flex", gap: 1, alignItems: "center" }}>
                <TextField size="small" fullWidth value={path} disabled={disabled} onChange={(event) => setPaths(key, paths.map((p, i) => (i === at ? event.target.value : p)))} />
                {path && (
                  <Button size="small" color="inherit" href={fileUrl(path)} target="_blank">
                    Preview
                  </Button>
                )}
                <IconButton size="small" aria-label={`Remove ${path}`} disabled={disabled} onClick={() => setPaths(key, paths.filter((_, i) => i !== at))}>
                  ×
                </IconButton>
              </Box>
            ))}
            {messagesFor(errors, `${prefix}.${key}`).map((message) => (
              <Typography key={message} color="error" variant="caption">
                {message}
              </Typography>
            ))}
            <Box sx={{ display: "flex", gap: 1 }}>
              <Button size="small" color="inherit" variant="outlined" disabled={disabled} onClick={() => setPaths(key, [...paths, ""])}>
                Add path
              </Button>
              <Button size="small" color="inherit" variant="outlined" disabled={disabled} onClick={() => choose(key)}>
                Upload file
              </Button>
              <Button size="small" color="inherit" disabled={disabled} onClick={() => setPaths(key, [])}>
                Remove input
              </Button>
            </Box>
          </Box>
        );
      })}
      <Box sx={{ display: "flex", gap: 1 }}>
        <TextField size="small" label="Input name" value={name} disabled={disabled} onChange={(event) => setName(event.target.value)} />
        <Button
          variant="outlined"
          color="inherit"
          disabled={disabled || name.trim() === "" || names.includes(name.trim())}
          onClick={() => {
            onChange({ ...inputs, [name.trim()]: [{ location: "external", path: "" }] });
            setName("");
          }}
        >
          Add input
        </Button>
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
