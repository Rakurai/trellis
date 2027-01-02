import { checkAssignment } from "./media";
import { ImportInput } from "./ImportInput";
import { useRef, useState } from "react";
import { useTransfers } from "./useTransfers";
import { Box, Button, Chip, MenuItem, TextField, Typography } from "@mui/material";
import { ProjectFiles } from "./ProjectFiles";
import { type FieldError, type Json, type Schema, inspectMedia, upload } from "./studio";
import { MediaPreview } from "./MediaView";
import { type MediaKind, Section, UseSelected, asRecord, messagesFor, refPaths } from "./EditFields";
import { mono, quiet } from "./theme";

export type Slot = { name: string; nodes: string[]; kind: MediaKind };

const KIND_NAME: Record<MediaKind, string> = { image: "Image", video: "Movie" };

/**
 * The file bindings a reviewed workflow expects: the typed slots its adapter declares, the legacy image map, then any
 * other input still unresolved. A binding keeps the kind of its first declaration.
 */
export function mediaSlots(review: Schema["Review"] | null): Slot[] {
  const slots = new Map<string, Slot>();
  const add = (name: string, node: string | undefined, kind: MediaKind) => {
    const slot = slots.get(name) ?? { name, nodes: [], kind };
    if (node !== undefined && !slot.nodes.includes(node)) slot.nodes.push(node);
    slots.set(name, slot);
  };
  for (const { node, binding, kind } of review?.controls?.slots ?? []) add(binding, node, kind);
  for (const [node, name] of Object.entries(asRecord(review?.controls?.images)))
    if (typeof name === "string") add(name, node, "image");
  for (const { field } of review?.unresolved ?? []) {
    const name = field.startsWith("inputs.") ? field.slice(7) : "";
    if (name && !slots.has(name)) add(name, undefined, "image");
  }
  return [...slots.values()];
}

export function expectedOutputs(review: Schema["Review"] | null, inherited: boolean) {
  const kinds = new Set(review?.controls?.savers?.map((saver) => saver.kind));
  if (!kinds.size) return "To be determined";
  const outputs = [kinds.has("image") && "Still", kinds.has("video") && "Video"].filter(Boolean).join(" + ");
  return inherited ? `Basis · ${outputs} (may change)` : outputs;
}

/** The outputs the workflow must deliver, as its adapter declares them. */
export function MediaSavers({ review, inherited }: { review: Schema["Review"] | null; inherited?: boolean }) {
  const savers = review?.controls?.savers ?? [];
  if (savers.length === 0) return null;
  return (
    <Section
      title={inherited ? "Basis saves" : "Expected saves"}
      note={inherited ? "The instruction may change these requirements." :
        "Every listed saver must deliver a fresh result for a sample to complete."}
    >
      {savers.map(({ node, kind, minimum }) => (
        <Typography key={`${node}:${kind}`} sx={mono}>
          {`node ${node} · ${kind === "video" ? "movie" : "image"} · at least ${minimum}`}
        </Typography>
      ))}
    </Section>
  );
}

type Props = {
  adoption?: number;
  override?: boolean;
  inputs: Json;
  captured: Json;
  project: string | undefined;
  disabled: boolean;
  errors: FieldError[];
  onAssignment?: (name: string, error?: string) => void;
  onAssign: (name: string, path: string, from?: string) => void;
};

export function ImageSlots({ slots, ...props }: Props & { slots: Slot[] }) {
  return (
    <Section title={props.override ? "Render override slots" : `${[...new Set(slots.map((slot) => KIND_NAME[slot.kind]))].join(" and ")} inputs`}>
      {slots.map((slot) => (
        <ImageSlot
          key={JSON.stringify([slot, props.adoption, props.project, props.inputs[slot.name]])}
          slot={slot}
          {...props}
        />
      ))}
    </Section>
  );
}

/** Import, upload and build-source inspection compete for the same binding. */
function ImageSlot({ override, slot: { name, nodes, kind }, inputs, captured, project, disabled, errors, onAssign, onAssignment }: Props & { slot: Slot }) {
  const picker = useRef<HTMLInputElement>(null);
  const label = KIND_NAME[kind];
  const transfers = useTransfers();
  const [failure, setFailure] = useState("");
  const resolveFile = async (file: File | { from: string; path: string }) => {
    if (!(file instanceof File)) {
      if (!project) throw new Error("Open a project first.");
      const facts = await inspectMedia(project, file.path);
      checkAssignment(facts);
      if (facts.kind !== kind) throw new Error(facts.reason ?? `${name} needs ${kind === "video" ? "a movie" : "an image"}.`);
      return file.path;
    }
    const stored = await upload(file, project);
    checkAssignment(stored.media);
    if (stored.media ? stored.media.kind !== kind : !stored.media_type.startsWith(`${kind}/`))
      throw new Error(`${name} needs ${kind === "video" ? "a movie" : "an image"}, not ${stored.media_type}.`);
    return stored.path;
  };
  const transfer = async (file: File | { from: string; path: string }) => {
    const finish = transfers.replace();
    setFailure("");
    let path: string;
    try {
      path = await resolveFile(file);
    } catch (reason) {
      if (finish()) onError(reason instanceof Error ? reason : new Error("File assignment failed."));
      return;
    }
    if (finish()) onAssign(name, path, file instanceof File ? undefined : file.from);
  };
  const assigned = refPaths(inputs[name]).filter(Boolean);
  const original = refPaths(captured[name]).filter(Boolean);
  const inherited = assigned.length === 0 ? original : [];
  const field = `${override ? "execution." : ""}inputs.${name}`;
  const messages = messagesFor(errors, field);
  const onError = (error: Error) => {
    if (onAssignment) onAssignment(name, error.message);
    else setFailure(error.message);
  };
  const choose = (path: string, from?: string) => {
    transfers.cancel();
    setFailure("");
    onAssign(name, path, from);
  };
  const build = override ? captured : { ...captured, ...inputs };
  const available = Object.keys(build).filter((key) =>
    key !== name && !Array.isArray(build[key]) && refPaths(build[key])[0]?.trim()
  );
  return (
    <Box
      role="group"
      aria-label={`${override ? "Override " : ""}${label} ${name}`}
      data-field={field}
      sx={{ display: "flex", flexDirection: "column", gap: 0.75, p: 1, border: 1, borderColor: "divider", borderRadius: 1 }}
    >
      <Box sx={{ display: "flex", gap: 1, alignItems: "center", flexWrap: "wrap" }}>
        <Typography sx={mono}>{name}</Typography>
        {nodes.map((node) => (
          <Chip key={node} size="small" variant="outlined" label={`node ${node}`} />
        ))}
        {inherited.length > 0 && <Chip size="small" label={override ? "Build input" : "From capture"} />}
      </Box>
      {[...assigned, ...inherited].map((path) => (
        <Box key={path} sx={{ display: "flex", gap: 1, alignItems: "center" }}>
          <MediaPreview
            path={path}
            label={`${name} preview`}
            style={{ width: 48, height: 48, objectFit: "contain", borderRadius: 4 }}
          />
          <ImportInput replace={transfers.replace} project={project} path={path} disabled={disabled} onError={onError} choose={choose} accept={`${kind}/*`} />
          <Typography sx={{ ...quiet, overflowWrap: "anywhere" }}>{path.split("/").at(-1)}</Typography>
        </Box>
      ))}
      {!override && assigned.length + inherited.length === 0 && messages.length === 0 && (
        <Typography color="warning.main" variant="caption">
          {`Needs ${kind === "video" ? "a movie" : "an image"}.`}
        </Typography>
      )}
      {messages.map((message) => (
        <Typography key={message} color="error" variant="caption">
          {message}
        </Typography>
      ))}
      {failure && (
        <Typography color="error" variant="caption">
          {failure}
        </Typography>
      )}
      <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap" }}>
        <Button
          size="small"
          variant="outlined"
          color="inherit"
          disabled={disabled}
          onClick={() => picker.current?.click()}
        >
          Upload file
        </Button>
        <input
          ref={picker}
          type="file"
          accept={`${kind}/*`}
          hidden
          disabled={disabled}
          onChange={(event) => {
            const file = event.target.files?.[0];
            event.target.value = "";
            if (file) void transfer(file);
          }}
        />
        <ProjectFiles project={project} disabled={disabled} choose={(file) => choose(file.path)} kind={kind} />
        <UseSelected kind={kind} disabled={disabled} onUse={(path) => choose(path)} />
        {available.length > 0 && (
          <TextField
            select
            label="Use build input"
            size="small"
            sx={{ minWidth: 160 }}
            disabled={disabled}
            value=""
            onChange={(event) => {
              const from = event.target.value;
              const path = refPaths(build[from])[0];
              if (path) void transfer({ from, path });
            }}
          >
            {available.map((key) => <MenuItem key={key} value={key}>{key}</MenuItem>)}
          </TextField>
        )}
        {assigned.length > 0 && (override || assigned[0] !== original[0]) && (
          <Button size="small" disabled={disabled} onClick={() => choose(override ? "" : original[0] ?? "")}>
            {override ? "Clear override" : original.length ? "Restore original" : "Clear"}
          </Button>
        )}
      </Box>
    </Box>
  );
}
