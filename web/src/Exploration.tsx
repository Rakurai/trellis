import { Box, Button, ButtonBase, Chip, LinearProgress, Link, TextField, Typography } from "@mui/material";
import type { ReactNode } from "react";
import { Link as RouterLink } from "react-router-dom";
import { ACCENT, card, quiet } from "./MainDraft";
import type { Place } from "./MainCurrent";

/*
 * The parts of an exploration workspace: the starting picture, the brief to review and approve, the progress of the work with its
 * stop control, the iterations as they arrive in runs, and the selected iteration. They take concrete values and callbacks and know
 * nothing of where an exploration, its pictures or its pace come from, so a composition supplies them from its own source.
 */

const heading = { fontSize: 13.5, fontWeight: 600 } as const;

/** The picture an exploration began from, with the words that say where it came from. */
export function StartingPoint({ picture, origin, note, width = 320 }: { picture: string; origin: Place; note: string; width?: number }) {
  return (
    <Box component="figure" sx={{ ...card, m: 0, p: 1, width: "100%", maxWidth: width + 16, display: "flex", flexDirection: "column", gap: 1 }}>
      <Box component="img" src={picture} alt="Starting picture" sx={{ width: "100%", borderRadius: "7px", display: "block", bgcolor: "#101114" }} />
      <Box component="figcaption" sx={{ display: "flex", flexDirection: "column", gap: 0.25, px: 0.5, pb: 0.5 }}>
        <Typography sx={{ fontSize: 12.5, color: "text.secondary" }}>Starting picture</Typography>
        <Link component={RouterLink} to={origin.link} underline="hover" sx={{ fontSize: 14, fontWeight: 600, color: "text.primary" }}>
          {origin.label}
        </Link>
        <Typography sx={quiet}>{note}</Typography>
      </Box>
    </Box>
  );
}

/** One thing the brief states: what it is and what it says. */
function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <Box sx={{ display: "grid", gridTemplateColumns: "104px 1fr", gap: 1, alignItems: "baseline" }}>
      <Typography component="dt" sx={{ ...quiet, fontWeight: 600 }}>
        {name}
      </Typography>
      <Typography component="dd" sx={{ fontSize: 13, m: 0 }}>
        {children}
      </Typography>
    </Box>
  );
}

export interface BriefChoice {
  value: string;
  label: string;
}

/**
 * What the exploration will do, for the operator to read, edit and approve: the goal as an editable text, the starting inputs and
 * what may change, the measurement to ask for, the budget and the baseline. Approving is the one way to start; opening or editing
 * starts nothing.
 */
export function ExplorationBrief({
  goal,
  onGoal,
  inputs,
  allowed,
  measurement,
  budget,
  baseline,
  note,
  onApprove,
}: {
  goal: string;
  onGoal: (text: string) => void;
  /** The starting inputs, by the words an operator uses for them. */
  inputs: string[];
  /** What the exploration may change. */
  allowed: string;
  measurement: { value: string; choices: BriefChoice[]; onChange: (value: string) => void };
  /** What the work may use: how many iterations, in how many runs, and what that costs. */
  budget: string;
  /** What the exploration is measured against and whether a render is needed for it. */
  baseline: string;
  note: string;
  onApprove: () => void;
}) {
  return (
    <Box component="section" aria-label="Brief" sx={{ ...card, p: 2, display: "flex", flexDirection: "column", gap: 1.5 }}>
      <Typography component="h2" sx={{ fontSize: 16, fontWeight: 600 }}>
        Review the exploration
      </Typography>
      <TextField label="Goal" size="small" multiline minRows={2} maxRows={4} value={goal} onChange={(event) => onGoal(event.target.value)} />
      <Box component="dl" sx={{ m: 0, display: "flex", flexDirection: "column", gap: 0.75 }}>
        <Fact name="Starting inputs">{inputs.join(" · ")}</Fact>
        <Fact name="May change">{allowed}</Fact>
        <Fact name="Baseline">{baseline}</Fact>
        <Fact name="Budget">{budget}</Fact>
      </Box>
      <TextField select size="small" label="Measure with" value={measurement.value} onChange={(event) => measurement.onChange(event.target.value)} slotProps={{ select: { native: true }, inputLabel: { shrink: true } }}>
        {measurement.choices.map((choice) => (
          <option key={choice.value} value={choice.value}>
            {choice.label}
          </option>
        ))}
      </TextField>
      <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, flexWrap: "wrap" }}>
        <Button variant="contained" onClick={onApprove}>
          Approve exploration
        </Button>
        <Typography sx={{ ...quiet, flex: 1, minWidth: 180 }}>{note}</Typography>
      </Box>
    </Box>
  );
}

/** How the work stands: the count, the bar and, while it runs, the way to stop it. Stopping keeps what has arrived. */
export function ExplorationProgress({
  state,
  done,
  total,
  summary,
  onStop,
}: {
  state: "running" | "stopped" | "finished";
  done: number;
  total: number;
  /** One line on what has happened and what remains. */
  summary: string;
  onStop: () => void;
}) {
  const title = state === "running" ? "Exploring" : state === "stopped" ? "Stopped" : "Finished";
  return (
    <Box component="section" aria-label="Progress" sx={{ ...card, p: 1.5, display: "flex", alignItems: "center", gap: 2 }}>
      <Box sx={{ flex: 1, minWidth: 0, display: "flex", flexDirection: "column", gap: 0.75 }}>
        <Box sx={{ display: "flex", alignItems: "baseline", gap: 1.5 }}>
          <Typography component="h2" sx={{ fontSize: 15, fontWeight: 600 }}>
            {title}
          </Typography>
          <Typography sx={{ fontSize: 13, color: "text.secondary" }}>{`${done} of ${total} iterations`}</Typography>
        </Box>
        <LinearProgress
          variant="determinate"
          value={total === 0 ? 0 : (done / total) * 100}
          aria-label="Iterations done"
          color={state === "stopped" ? "warning" : state === "finished" ? "success" : "primary"}
          sx={{ height: 6, borderRadius: 3 }}
        />
        <Typography sx={quiet}>{summary}</Typography>
      </Box>
      {state === "running" && (
        <Button variant="outlined" color="inherit" onClick={onStop} sx={{ flex: "none" }}>
          Stop exploration
        </Button>
      )}
    </Box>
  );
}

/** One iteration that has arrived. */
export interface ExploredCard {
  id: string;
  name: string;
  picture: string;
  run: number;
  /** What its assessment says, in words. */
  outcome: string;
}

function ResultCard({ item, selected, onSelect }: { item: ExploredCard; selected: boolean; onSelect: () => void }) {
  return (
    <ButtonBase
      aria-pressed={selected}
      onClick={onSelect}
      sx={{
        width: "100%",
        justifyContent: "flex-start",
        textAlign: "left",
        gap: 1.25,
        p: "5px 10px 5px 5px",
        borderRadius: "8px",
        border: `1px solid ${selected ? ACCENT : "#2A2E35"}`,
        bgcolor: selected ? "rgba(122,167,255,.14)" : "transparent",
        boxShadow: selected ? `inset 3px 0 0 ${ACCENT}` : "none",
        "&:hover": { bgcolor: selected ? "rgba(122,167,255,.18)" : "#22262D" },
        "&:focus-visible": { outline: `2px solid ${ACCENT}`, outlineOffset: 1 },
      }}
    >
      <Box component="img" src={item.picture} alt="" sx={{ width: 64, height: 40, objectFit: "cover", borderRadius: "4px", flex: "none", display: "block" }} />
      <Box component="span" sx={{ display: "flex", flexDirection: "column", minWidth: 0, lineHeight: 1.3 }}>
        <Box component="span" sx={{ fontSize: 13, fontWeight: 600 }}>
          {item.name}
        </Box>
        <Box component="span" sx={{ fontSize: 11.5, color: selected ? ACCENT : "text.secondary" }}>
          {selected ? `Selected · ${item.outcome}` : `Finished · ${item.outcome}`}
        </Box>
      </Box>
    </ButtonBase>
  );
}

/** The work that is going on now: not a result yet, so not something to select. */
function Underway({ number, total }: { number: number; total: number }) {
  return (
    <Box
      component="li"
      sx={{ listStyle: "none", p: "7px 10px", borderRadius: "8px", border: "1px dashed #3A3F47", display: "flex", flexDirection: "column", gap: 0.75 }}
    >
      <Typography sx={{ fontSize: 12.5, color: "text.secondary" }}>{`Running iteration ${number} of ${total}`}</Typography>
      <LinearProgress aria-hidden sx={{ height: 3, borderRadius: 2 }} />
    </Box>
  );
}

/**
 * The iterations that have arrived, grouped by run, each a button that says whether it is selected. Arrivals are added in place and
 * change nothing already there. `underway` is the iteration being worked on, shown apart from the results.
 */
export function ExplorationResults({
  cards,
  selected,
  onSelect,
  underway,
  total,
}: {
  cards: ExploredCard[];
  selected: string | null;
  onSelect: (id: string) => void;
  underway: { number: number; run: number } | null;
  total: number;
}) {
  const runs = [...new Set([...cards.map((each) => each.run), ...(underway ? [underway.run] : [])])].sort((a, b) => a - b);
  return (
    <Box component="section" aria-label="Exploration results" sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
      <Typography component="h2" sx={heading}>
        Iterations
      </Typography>
      {cards.length === 0 && !underway && <Typography sx={quiet}>No iteration arrived. Nothing more will run.</Typography>}
      {runs.map((run) => (
        <Box key={run} role="group" aria-label={`Run ${run}`} sx={{ display: "flex", flexDirection: "column", gap: 0.75 }}>
          <Typography sx={{ ...quiet, fontWeight: 600, textTransform: "uppercase", letterSpacing: ".06em", fontSize: 11.5 }}>{`Run ${run}`}</Typography>
          <Box component="ul" sx={{ m: 0, p: 0, display: "flex", flexDirection: "column", gap: 0.75 }}>
            {cards
              .filter((each) => each.run === run)
              .map((each) => (
                <Box component="li" key={each.id} sx={{ listStyle: "none" }}>
                  <ResultCard item={each} selected={each.id === selected} onSelect={() => onSelect(each.id)} />
                </Box>
              ))}
            {underway?.run === run && <Underway number={underway.number} total={total} />}
          </Box>
        </Box>
      ))}
    </Box>
  );
}

/**
 * The iteration the operator chose: where it stands, what it was built on and the way to open its result, then its own record,
 * passed as `children`. `actions` are the next steps a composition offers for it.
 */
export function SelectedResult({
  status,
  parent,
  open,
  actions,
  children,
}: {
  status: string;
  /** What it was built on. */
  parent: Place;
  /** Its own page. */
  open: Place;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <Box component="section" aria-label="Selected result" sx={{ ...card, p: 1.5 }}>
      <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap" }}>
        <Chip label={status} size="small" sx={{ height: 22, fontSize: 11.5, color: ACCENT, bgcolor: "rgba(122,167,255,.14)", border: `1px solid ${ACCENT}` }} />
        <Typography sx={{ fontSize: 12.5, color: "text.secondary" }}>
          {"Built on "}
          <Link component={RouterLink} to={parent.link} sx={{ fontSize: 12.5 }}>
            {parent.label}
          </Link>
        </Typography>
        <Box sx={{ ml: "auto", display: "flex", alignItems: "center", gap: 1 }}>
          {actions}
          <Link component={RouterLink} to={open.link} sx={{ fontSize: 13 }}>
            {open.label}
          </Link>
        </Box>
      </Box>
      {children}
    </Box>
  );
}

/** The native choice of what a comparison is with. The selection does not change with it. */
export function CompareWith({ value, choices, onChange }: { value: string; choices: BriefChoice[]; onChange: (value: string) => void }) {
  return (
    <TextField select size="small" label="Compare with" value={value} onChange={(event) => onChange(event.target.value)} slotProps={{ select: { native: true } }} sx={{ minWidth: 190 }}>
      {choices.map((choice) => (
        <option key={choice.value} value={choice.value}>
          {choice.label}
        </option>
      ))}
    </TextField>
  );
}
