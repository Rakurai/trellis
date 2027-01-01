import { ImportInput } from "./ImportInput";
import { useRef } from "react";
import { useMutation } from "@tanstack/react-query";
import { Box, Button, Chip, MenuItem, TextField, Typography } from "@mui/material";
import { ProjectFiles } from "./ProjectFiles";
import { type FieldError, type Json, type Schema, useFileUrl, upload } from "./studio";
import { Section, asRecord, messagesFor, refPaths } from "./EditFields";
import { mono, quiet } from "./theme";

export type Slot = { name: string; nodes: string[] };

/** The image bindings a reviewed workflow expects: those its nodes use, then any other input still unresolved. */
export function imageSlots(review: Schema["Review"] | null): Slot[] {
  const slots = new Map<string, string[]>();
  for (const [node, name] of Object.entries(asRecord(review?.controls?.images)))
    if (typeof name === "string") slots.set(name, [...(slots.get(name) ?? []), node]);
  for (const { field } of review?.unresolved ?? []) {
    const name = field.startsWith("inputs.") ? field.slice(7) : "";
    if (name && !slots.has(name)) slots.set(name, []);
  }
  return [...slots].map(([name, nodes]) => ({ name, nodes }));
}

type Props = {
  inputs: Json;
  captured: Json;
  project: string | undefined;
  disabled: boolean;
  errors: FieldError[];
  onAssign: (name: string, path: string, from?: string) => void;
};

export function ImageSlots({ slots, ...props }: Props & { slots: Slot[] }) {
  return (
    <Section title="Image inputs">
      {slots.map((slot) => (
        <ImageSlot
          key={JSON.stringify([slot, props.project, props.disabled, props.inputs[slot.name]])}
          slot={slot}
          {...props}
        />
      ))}
    </Section>
  );
}

/** Per-call mutation callbacks follow the newest upload only and detach if the destination changes. */
function ImageSlot({ slot: { name, nodes }, inputs, captured, project, disabled, errors, onAssign }: Props & { slot: Slot }) {
  const fileUrl = useFileUrl();
  const picker = useRef<HTMLInputElement>(null);
  const transfer = useMutation({ mutationFn: (file: File) => upload(file, project) });
  const assigned = refPaths(inputs[name]).filter(Boolean);
  const original = refPaths(captured[name]).filter(Boolean);
  const inherited = assigned.length === 0 ? original : [];
  const messages = messagesFor(errors, `inputs.${name}`);
  const choose = (path: string, from?: string) => {
    transfer.reset();
    onAssign(name, path, from);
  };
  const available = Object.keys(inputs).filter((key) =>
    key !== name && !Array.isArray(inputs[key]) && refPaths(inputs[key])[0]?.trim()
  );
  return (
    <Box
      role="group"
      aria-label={`Image ${name}`}
      data-field={`inputs.${name}`}
      sx={{ display: "flex", flexDirection: "column", gap: 0.75, p: 1, border: 1, borderColor: "divider", borderRadius: 1 }}
    >
      <Box sx={{ display: "flex", gap: 1, alignItems: "center", flexWrap: "wrap" }}>
        <Typography sx={mono}>{name}</Typography>
        {nodes.map((node) => (
          <Chip key={node} size="small" variant="outlined" label={`node ${node}`} />
        ))}
        {inherited.length > 0 && <Chip size="small" label="From capture" />}
      </Box>
      {[...assigned, ...inherited].map((path) => (
        <Box key={path} sx={{ display: "flex", gap: 1, alignItems: "center" }}>
          <Box
            component="img"
            src={fileUrl(path)}
            alt={`${name} preview`}
            sx={{ width: 48, height: 48, objectFit: "contain", borderRadius: 1 }}
          />
          <ImportInput project={project} path={path} disabled={disabled} choose={choose} />
          <Typography sx={{ ...quiet, overflowWrap: "anywhere" }}>{path.split("/").at(-1)}</Typography>
        </Box>
      ))}
      {assigned.length + inherited.length === 0 && messages.length === 0 && (
        <Typography color="warning.main" variant="caption">
          Needs an image.
        </Typography>
      )}
      {messages.map((message) => (
        <Typography key={message} color="error" variant="caption">
          {message}
        </Typography>
      ))}
      {transfer.error && (
        <Typography color="error" variant="caption">
          {transfer.error.message}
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
          accept="image/*"
          hidden
          disabled={disabled}
          onChange={(event) => {
            const file = event.target.files?.[0];
            event.target.value = "";
            if (file) transfer.mutate(file, { onSuccess: (uploaded) => onAssign(name, uploaded.path) });
          }}
        />
        <ProjectFiles project={project} disabled={disabled} choose={(file) => choose(file.path)} imagesOnly />
        {available.length > 0 && (
          <TextField
            select
            label="Use build input"
            size="small"
            sx={{ minWidth: 160 }}
            disabled={disabled}
            value=""
            onChange={(event) => choose(refPaths(inputs[event.target.value])[0] ?? "", event.target.value)}
          >
            {available.map((key) => <MenuItem key={key} value={key}>{key}</MenuItem>)}
          </TextField>
        )}
        {assigned.length > 0 && assigned[0] !== original[0] && (
          <Button size="small" disabled={disabled} onClick={() => choose(original[0] ?? "")}>
            {original.length ? "Restore original" : "Clear"}
          </Button>
        )}
      </Box>
    </Box>
  );
}
