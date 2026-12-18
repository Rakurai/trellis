import { Box, Button, Checkbox, FormControlLabel, Link, Typography } from "@mui/material";
import type { ReactNode } from "react";
import { Link as RouterLink } from "react-router-dom";
import { card, quiet } from "./MainDraft";

/*
 * The parts of an Integration review: the earlier finding to adapt, the Main it would be adapted to, and the plan to approve or
 * decline. They take concrete values and callbacks and know nothing of where a finding, Main or its pictures come from.
 */

const heading = { fontSize: 13.5, fontWeight: 600 } as const;

/** An input as the review states it: the role it plays and the file it was recorded under. */
export interface ReviewedInput {
  role: string;
  filename: string;
}

function Picture({ src, name, width }: { src: string; name: string; width: number }) {
  return <Box component="img" src={src} alt={name} sx={{ width, maxWidth: "45%", flex: "none", borderRadius: "7px", display: "block", bgcolor: "#101114", alignSelf: "flex-start" }} />;
}

/** The inputs by the role each plays, one list item for each. */
function Inputs({ inputs }: { inputs: ReviewedInput[] }) {
  return (
    <Box component="ul" aria-label="Inputs" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: 0.25 }}>
      {inputs.map((input) => (
        <Box component="li" key={input.role} aria-label={input.role} sx={{ fontSize: 12.5 }}>
          <Box component="span" sx={{ fontWeight: 600, mr: 1 }}>
            {input.role}
          </Box>
          <Box component="span" sx={{ color: "text.secondary" }}>
            {input.filename}
          </Box>
        </Box>
      ))}
    </Box>
  );
}

/** One effect the finding's evidence shows, and whether the operator chose to adapt it. */
export interface EffectChoice {
  id: string;
  label: string;
  checked: boolean;
}

/** The earlier iteration: its picture, its inputs and one checkbox for each effect it shows. */
export function SourceFinding({
  name,
  link,
  picture,
  inputs,
  effects,
  onToggle,
  locked,
  compact,
}: {
  name: string;
  link: string;
  picture: string;
  inputs: ReviewedInput[];
  effects: EffectChoice[];
  onToggle: (id: string, on: boolean) => void;
  /** The choice is settled: it is shown and cannot be changed. */
  locked: boolean;
  compact: boolean;
}) {
  return (
    <Box component="section" aria-label="Source finding" sx={{ ...card, p: 1.5, display: "flex", gap: 1.5, minWidth: 0 }}>
      <Picture src={picture} name="Source picture" width={compact ? 128 : 200} />
      <Box sx={{ flex: 1, minWidth: 0, display: "flex", flexDirection: "column", gap: 1 }}>
        <Box>
          <Typography sx={{ ...quiet, fontWeight: 600, textTransform: "uppercase", letterSpacing: ".06em", fontSize: 11.5 }}>Source · earlier exploration</Typography>
          <Link component={RouterLink} to={link} underline="hover" sx={{ fontSize: 14, fontWeight: 600, color: "text.primary" }}>
            {name}
          </Link>
        </Box>
        <Box component="fieldset" disabled={locked} sx={{ m: 0, p: 0, border: 0, minWidth: 0 }}>
          <Typography component="legend" sx={{ ...quiet, p: 0, mb: 0.25 }}>
            Effects its picture shows
          </Typography>
          <Box sx={{ display: "flex", flexWrap: "wrap", columnGap: 2 }}>
            {effects.map((effect) => (
              <FormControlLabel
                key={effect.id}
                sx={{ m: 0 }}
                control={<Checkbox size="small" checked={effect.checked} onChange={(event) => onToggle(effect.id, event.target.checked)} sx={{ p: 0.5 }} />}
                label={<Typography sx={{ fontSize: 13 }}>{effect.label}</Typography>}
              />
            ))}
          </Box>
        </Box>
        <Inputs inputs={inputs} />
      </Box>
    </Box>
  );
}

/** What Main holds now: its latest picture, the inputs it takes by role, its settings that matter here and the revision it is. */
export function CurrentMainReview({
  name,
  link,
  picture,
  inputs,
  kept,
  compact,
}: {
  /** The revision in words, such as "Main revision 3". */
  name: string;
  link: string;
  picture: string;
  inputs: ReviewedInput[];
  /** What the adaptation keeps, such as the tint. */
  kept: string[];
  compact: boolean;
}) {
  return (
    <Box component="section" aria-label="Current Main" sx={{ ...card, p: 1.5, display: "flex", gap: 1.5, minWidth: 0 }}>
      <Picture src={picture} name={`Picture of ${name}`} width={compact ? 128 : 200} />
      <Box sx={{ flex: 1, minWidth: 0, display: "flex", flexDirection: "column", gap: 1 }}>
        <Box>
          <Typography sx={{ ...quiet, fontWeight: 600, textTransform: "uppercase", letterSpacing: ".06em", fontSize: 11.5 }}>Current Main</Typography>
          <Link component={RouterLink} to={link} underline="hover" sx={{ fontSize: 14, fontWeight: 600, color: "text.primary" }}>
            {name}
          </Link>
        </Box>
        {kept.length > 0 && <Typography sx={{ ...quiet, fontSize: 12.5 }}>{kept.join(" · ")}</Typography>}
        <Inputs inputs={inputs} />
      </Box>
    </Box>
  );
}

/** A button of the plan: what it says and what it does. */
export interface PlanAction {
  label: string;
  onClick: () => void;
  disabled?: boolean;
}

/**
 * What the adaptation will and will not do, for the operator to approve or decline. Approving is the one way work starts; opening,
 * choosing an effect or reviewing again starts nothing.
 */
export function AdaptationPlan({
  constraints,
  budget,
  status,
  notice,
  approve,
  decline,
  reviewAgain,
  children,
}: {
  constraints: string[];
  budget: string;
  /** Where the adaptation stands, in a sentence. */
  status: string;
  /** Something the operator must know before going on, such as that Main has moved. */
  notice: ReactNode;
  approve: PlanAction | null;
  decline: PlanAction | null;
  reviewAgain: PlanAction | null;
  children?: ReactNode;
}) {
  return (
    <Box component="section" aria-label="Adaptation" sx={{ ...card, p: 1.5, display: "flex", flexDirection: "column", gap: 1 }}>
      <Typography component="h2" sx={heading}>
        Adaptation on current Main
      </Typography>
      <Box component="ul" aria-label="Constraints" sx={{ m: 0, pl: 2.25 }}>
        {constraints.map((line) => (
          <Typography component="li" key={line} sx={{ fontSize: 13 }}>
            {line}
          </Typography>
        ))}
      </Box>
      <Typography sx={{ fontSize: 13 }}>{budget}</Typography>
      {notice && (
        <Typography role="status" sx={{ fontSize: 13, color: "warning.main" }}>
          {notice}
        </Typography>
      )}
      <Typography sx={quiet}>{status}</Typography>
      <Box sx={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 1 }}>
        {approve && (
          <Button variant="contained" size="small" disabled={approve.disabled} onClick={approve.onClick}>
            {approve.label}
          </Button>
        )}
        {reviewAgain && (
          <Button variant="outlined" size="small" onClick={reviewAgain.onClick}>
            {reviewAgain.label}
          </Button>
        )}
        {decline && (
          <Button variant="outlined" color="inherit" size="small" onClick={decline.onClick}>
            {decline.label}
          </Button>
        )}
      </Box>
      {children}
    </Box>
  );
}
