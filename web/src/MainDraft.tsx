import { Box, Button, FormControlLabel, Link, Radio, RadioGroup, TextField, Typography } from "@mui/material";
import { Fragment, type ReactNode } from "react";
import { Link as RouterLink } from "react-router-dom";
import { Disclosure } from "./Disclosure";
import { viewportHeight } from "./theme";

/*
 * The controls of Main's working place: choosing an image for each input, the settings, the picture the choices would draw, what
 * the version will run and its approval. They take concrete values and callbacks and know nothing of where a draft comes from, how
 * its pictures are made or how an approval is carried out, so a composition supplies them from its own source.
 */

export const card = { bgcolor: "#1C1F24", border: "1px solid #2A2E35", borderRadius: "10px", p: 2 } as const;
export const quiet = { fontSize: 12.5, color: "text.secondary" } as const;
export const ACCENT = "#7AA7FF";
const heading = { fontSize: 13.5, fontWeight: 600 } as const;

/** Visually hidden but still operable, as a native input behind a styled label. */
export const hidden = { position: "absolute", opacity: 0, width: "1px", height: "1px", m: 0 } as const;

/** Somewhere a finished draft went: the words for it and its address. */
export interface Destination {
  label: string;
  link: string;
}

export interface Picture {
  id: string;
  name: string;
  /** What the image contributes to the result, in an operator's words. */
  purpose: string;
  src: string;
}

/** One image input: what it is for, the pictures to choose from and the id of the chosen one, if any. */
export interface ImageInput {
  role: string;
  purpose: string;
  pictures: Picture[];
  chosen: string | undefined;
  /** Taking the input out of the workflow, offered beside the input it affects. Choosing another image replaces it and keeps the input. */
  remove?: { label: string; onRemove: () => void };
}

function Choice({ picture, checked, role, onChoose, compact }: { picture: Picture; checked: boolean; role: string; onChoose: () => void; compact: boolean }) {
  return (
    <Box
      component="label"
      sx={{
        width: compact ? 88 : 104,
        display: "flex",
        flexDirection: "column",
        gap: 0.5,
        cursor: "pointer",
        position: "relative",
        p: "5px",
        borderRadius: "8px",
        border: `2px solid ${checked ? ACCENT : "transparent"}`,
        bgcolor: checked ? "rgba(122,167,255,.08)" : "transparent",
        "&:hover": { bgcolor: "#22262D" },
        "&:focus-within": { outline: `2px solid ${ACCENT}`, outlineOffset: 1 },
      }}
    >
      <Box component="input" type="radio" name={`image-${role}`} checked={checked} onChange={onChoose} sx={hidden} />
      <Box component="img" src={picture.src} alt="" sx={{ width: "100%", height: compact ? 48 : 58, objectFit: "cover", borderRadius: "5px", display: "block" }} />
      <Typography component="span" sx={{ fontSize: 12, lineHeight: 1.3, fontWeight: checked ? 600 : 400 }}>
        {picture.name}
      </Typography>
    </Box>
  );
}

/** One image input: what it contributes, the pictures to choose from side by side, and what the chosen one is for. */
function Slot({ input, onChoose, compact }: { input: ImageInput; onChoose: (role: string, pictureId: string) => void; compact: boolean }) {
  const { role } = input;
  const chosen = input.pictures.find((picture) => picture.id === input.chosen);
  return (
    <Box component="section" aria-labelledby={`slot-${role}`} sx={{ ...card, p: 1.5 }}>
      <Box sx={{ display: "flex", alignItems: "baseline", flexWrap: "wrap", gap: 1, mb: 1 }}>
        <Typography id={`slot-${role}`} component="h3" sx={heading}>
          {role}
        </Typography>
        <Typography component="span" sx={quiet}>
          {input.purpose}
        </Typography>
        {input.remove && (
          <Button size="small" variant="outlined" color="inherit" onClick={input.remove.onRemove} sx={{ ml: "auto", fontSize: 12, textTransform: "none" }}>
            {input.remove.label}
          </Button>
        )}
      </Box>
      <Box role="radiogroup" aria-label={role} sx={{ display: "flex", flexWrap: "wrap", gap: 1 }}>
        {input.pictures.map((picture) => (
          <Choice key={picture.id} picture={picture} role={role} checked={picture.id === chosen?.id} onChoose={() => onChoose(role, picture.id)} compact={compact} />
        ))}
      </Box>
      <Typography sx={{ ...quiet, mt: 1, color: chosen ? "text.primary" : "warning.main" }}>{chosen ? `${chosen.name}: ${chosen.purpose}` : "Choose an image"}</Typography>
    </Box>
  );
}

/** The images as parallel inputs to one generation: side by side in meaning, none feeding another. `compact` fits three choices across a narrow column. */
export function ImageInputs({ inputs, onChoose, compact = false }: { inputs: ImageInput[]; onChoose: (role: string, pictureId: string) => void; compact?: boolean }) {
  return (
    <Box component="section" aria-label="Image inputs" sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
      {inputs.length > 0 && <Typography sx={quiet}>{`${inputs.length === 1 ? "This image shapes" : "These images each shape"} one result, together with the settings below.`}</Typography>}
      {inputs.map((input) => (
        <Slot key={input.role} input={input} onChoose={onChoose} compact={compact} />
      ))}
      {inputs.length === 0 && <Typography sx={quiet}>This workflow takes no images.</Typography>}
    </Box>
  );
}

export interface SettingsProps {
  /** Film grain as typed, or null where the workflow has none. */
  grain: string | null;
  grainValid: boolean;
  sampler: string;
  samplers: readonly { value: string; label: string }[];
  seedPolicy: "fixed" | "random";
  /** The seed as typed. */
  seed: string;
  seedValid: boolean;
  onGrain: (grain: string) => void;
  onSampler: (sampler: string) => void;
  onSeedPolicy: (policy: "fixed" | "random") => void;
  onSeed: (seed: string) => void;
  /** Drop the explanatory lines under the fields, for a narrow column. */
  compact?: boolean;
}

export function SettingsControls(props: SettingsProps) {
  const seedFixed = props.seedPolicy === "fixed";
  return (
    <Box component="section" aria-labelledby="controls-heading" sx={{ ...card, display: "flex", flexDirection: "column", gap: 1.5 }}>
      <Typography id="controls-heading" component="h3" sx={heading}>
        Settings
      </Typography>
      <Box sx={{ display: "flex", flexWrap: "wrap", gap: 1.5 }}>
        {props.grain !== null && (
          <TextField
            size="small"
            type="number"
            label="Film grain strength"
            value={props.grain}
            onChange={(event) => props.onGrain(event.target.value)}
            error={!props.grainValid}
            helperText={props.grainValid ? (props.compact ? undefined : "0 is none, 1 is heavy") : "Use a number from 0 to 1"}
            slotProps={{ htmlInput: { min: 0, max: 1, step: 0.05 } }}
            sx={{ flex: "1 1 150px" }}
          />
        )}
        <TextField
          select
          size="small"
          label="Sampler"
          value={props.sampler}
          onChange={(event) => props.onSampler(event.target.value)}
          slotProps={{ select: { native: true } }}
          helperText={props.compact ? undefined : "How the picture is worked out"}
          sx={{ flex: "1 1 150px" }}
        >
          {props.samplers.map((each) => (
            <option key={each.value} value={each.value}>
              {each.label}
            </option>
          ))}
        </TextField>
      </Box>
      <Box>
        <RadioGroup row aria-label="Seed" value={props.seedPolicy} onChange={(event) => props.onSeedPolicy(event.target.value as "fixed" | "random")}>
          <FormControlLabel value="fixed" control={<Radio size="small" />} label={<Typography sx={{ fontSize: 13 }}>Use this seed</Typography>} />
          <FormControlLabel value="random" control={<Radio size="small" />} label={<Typography sx={{ fontSize: 13 }}>Random draw each render</Typography>} />
        </RadioGroup>
        <TextField
          size="small"
          type="number"
          label="Seed value"
          value={props.seed}
          disabled={!seedFixed}
          onChange={(event) => props.onSeed(event.target.value)}
          error={seedFixed && !props.seedValid}
          helperText={seedFixed && !props.compact ? "Zero is a seed like any other" : undefined}
          slotProps={{ htmlInput: { min: 0, step: 1 } }}
          sx={{ mt: 0.5, width: 190 }}
        />
      </Box>
    </Box>
  );
}

/** The picture the choices would draw, as they stand. Once the draft has been approved as it is, the result holds that picture instead. */
export function DraftPreview({
  src,
  approved,
  alt = "Expected output of this workflow",
  caption = "Expected output: your Composition's layout in your Palette, with your Texture and film grain.",
  width,
}: {
  src: string;
  approved: Destination | null;
  alt?: string;
  caption?: string;
  /** A narrower picture than the column, for a preview that sits beside other things. */
  width?: number | string;
}) {
  if (approved)
    return (
      <Box sx={{ ...card, p: 1.5 }}>
        <Typography sx={{ ...heading, mb: 0.25 }}>{`This draft is ${approved.label}`}</Typography>
        <Link component={RouterLink} to={approved.link} sx={{ fontSize: 13 }}>
          {`Open ${approved.label}`}
        </Link>
      </Box>
    );
  return (
    <Box component="figure" sx={{ ...card, m: 0, p: 1 }}>
      <Box component="img" src={src} alt={alt} sx={{ width: width ?? "100%", maxWidth: "100%", borderRadius: "6px", display: "block" }} />
      <Typography component="figcaption" sx={{ ...quiet, p: "5px 4px 1px", fontSize: 12 }}>
        {caption}
      </Typography>
    </Box>
  );
}

export interface ReviewProps {
  /** What each chosen image is for, by input. */
  bindings: { slot: string; purpose: string }[];
  settings: { name: string; value: string }[];
  cost: string;
  /** The one thing to do before the draft can be approved, or null when it can be. */
  next: string | null;
  approved: Destination | null;
  /** The line under the approval. */
  note: string;
  onApprove: () => void;
  /** What the approval is called. */
  approveLabel?: string;
  /** What this version changes from the one it started from, when it is a change to existing work. */
  changes?: string[];
  /** Something the operator should know before approving, such as a base that has moved. */
  notice?: string;
  /** Setting the draft aside instead of approving it, offered beside the approval while it can still be approved. */
  discard?: { label: string; onDiscard: () => void };
}

/** What the draft would use, the cost, and the one thing to do next, together: the approval is here, beside the cost. */
export function DraftReview({ bindings, settings, cost, next, approved, note, onApprove, approveLabel = "Approve this version", changes = [], notice, discard }: ReviewProps) {
  return (
    <Box component="section" aria-label="What this version will run" sx={{ ...card, display: "flex", flexDirection: "column", gap: 1, p: 1.5, borderColor: next === null ? "rgba(107,214,168,.45)" : "#2A2E35" }}>
      <Typography component="h3" sx={heading}>
        What this version will run
      </Typography>
      {notice && (
        <Typography role="note" sx={{ fontSize: 12.5, color: "warning.main" }}>
          {notice}
        </Typography>
      )}
      {changes.length > 0 && (
        <Box component="ul" aria-label="Changes to make" sx={{ m: 0, p: 0, pl: 2, display: "flex", flexDirection: "column", gap: 0.25 }}>
          {changes.map((change) => (
            <Typography component="li" key={change} sx={{ fontSize: 12.5 }}>
              {change}
            </Typography>
          ))}
        </Box>
      )}
      <Box component="dl" aria-label="Images" sx={{ m: 0, display: "grid", gridTemplateColumns: "auto 1fr", columnGap: 1.25, rowGap: 0.25, fontSize: 12.5 }}>
        {bindings.map((binding) => (
          <Fragment key={binding.slot}>
            <Box component="dt" sx={{ color: "text.secondary" }}>
              {binding.slot}
            </Box>
            <Box component="dd" sx={{ m: 0 }}>
              {binding.purpose}
            </Box>
          </Fragment>
        ))}
        {next !== null && bindings.length === 0 && <Typography sx={{ ...quiet, gridColumn: "1 / -1" }}>No images chosen yet</Typography>}
      </Box>
      <Box component="ul" aria-label="Chosen settings" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexWrap: "wrap", columnGap: 1.75, rowGap: 0.25 }}>
        {settings.map((setting, index) => (
          <Box component="li" key={setting.name} sx={{ fontSize: 12.5 }}>
            <Box component="span" sx={{ color: "text.secondary", mr: 0.5 }}>
              {setting.name}
            </Box>{" "}
            {setting.value}
            {index < settings.length - 1 ? "," : ""}
          </Box>
        ))}
      </Box>
      <Box sx={{ display: "flex", flexDirection: "column", gap: 1, pt: 0.75, borderTop: "1px solid #2A2E35" }}>
        <Typography sx={{ fontSize: 13, fontWeight: 600 }}>{cost}</Typography>
        <Box sx={{ display: "flex", alignItems: "center", flexWrap: "wrap", gap: 1 }}>
          {approved ? (
            <Link component={RouterLink} to={approved.link} sx={{ fontSize: 13 }}>
              {`Approved as ${approved.label}`}
            </Link>
          ) : next === null ? (
            <Button variant="contained" size="small" onClick={onApprove}>
              {approveLabel}
            </Button>
          ) : (
            <Typography role="status" sx={{ ...quiet, color: "warning.main" }}>{`Next: ${next}`}</Typography>
          )}
          {discard && !approved && (
            <Button variant="outlined" color="inherit" size="small" onClick={discard.onDiscard}>
              {discard.label}
            </Button>
          )}
        </Box>
      </Box>
      <Typography sx={{ ...quiet, fontSize: 12 }}>{note}</Typography>
    </Box>
  );
}

/** The exact steps behind the draft, each with the detail that identifies it, and any further notes, for anyone who needs them. */
export function WorkflowDetails({ steps, notes }: { steps: { title: string; detail: string }[]; notes: string[] }) {
  return (
    <Disclosure label="Workflow details">
      <Box component="ul" aria-label="Steps and identities" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: 0.5 }}>
        {steps.map((each, index) => (
          <Typography component="li" key={index} sx={{ fontSize: 12.5 }}>
            {each.title}{" "}
            <Box component="span" sx={{ fontFamily: "'JetBrains Mono', ui-monospace, Menlo, monospace", fontSize: 11.5, color: "text.secondary" }}>
              {each.detail}
            </Box>
          </Typography>
        ))}
        {notes.map((note) => (
          <Typography key={note} sx={quiet}>
            {note}
          </Typography>
        ))}
      </Box>
    </Disclosure>
  );
}

/**
 * Choosing on the left; on the right the picture, the review with its approval and the details. On a laptop the right column stays in
 * view while the choices scroll, and scrolls on its own when it is taller than the space.
 */
export function DraftLayout({ choosing, summary }: { choosing: ReactNode; summary: ReactNode }) {
  return (
    <Box sx={{ display: "flex", flexWrap: "wrap", gap: 2, alignItems: "flex-start" }}>
      <Box sx={{ flex: "1 1 360px", minWidth: 0, display: "flex", flexDirection: "column", gap: 1.25 }}>{choosing}</Box>
      <Box
        sx={{
          flex: "0 0 320px",
          maxWidth: "100%",
          display: "flex",
          flexDirection: "column",
          gap: 1.25,
          position: "sticky",
          top: 8,
          maxHeight: `calc(${viewportHeight} - 96px)`,
          overflowY: "auto",
        }}
      >
        {summary}
      </Box>
    </Box>
  );
}
