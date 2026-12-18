import { Alert, Box, Button, FormControlLabel, Radio, RadioGroup, TextField, Typography } from "@mui/material";
import { createContext, useContext, useRef, useState, useSyncExternalStore } from "react";
import { Disclosure } from "../Disclosure";
import type { MainPresentation } from "../mainPresentation";
import { Summary } from "../ProposalSummary";
import {
  alternativesFor,
  type Draft,
  draftFromWorkflow,
  EXAMPLE_DESCRIPTION,
  grainValid,
  missingSteps,
  needs,
  reviewOf,
  type SeedPolicy,
} from "./draft";
import { expectedOutput, type DemoPicture, picturesFor } from "./pictures";
import type { DemoSession } from "./session";

/** The session the workbench edits. The demo entry provides it above the real app. */
export const DemoSessionContext = createContext<DemoSession | null>(null);

const card = { bgcolor: "#1C1F24", border: "1px solid #2A2E35", borderRadius: "10px", p: 2 } as const;
const heading = { fontSize: 13.5, fontWeight: 600 } as const;
const quiet = { fontSize: 12.5, color: "text.secondary" } as const;
const ACCENT = "#7AA7FF";

/** What each input role asks of its image, in the words an operator would use. */
const ROLE_PURPOSE: Record<string, string> = {
  Composition: "Sets the layout and framing",
  Palette: "Sets the colours",
  Texture: "Sets the surface and grain feel",
};

const hidden = { position: "absolute", opacity: 0, width: "1px", height: "1px", m: 0 } as const;

function useSession(): DemoSession {
  const session = useContext(DemoSessionContext);
  if (!session) throw new Error("The demo workbench needs the demo session.");
  return session;
}

function Choice({ picture, checked, role, onChoose }: { picture: DemoPicture; checked: boolean; role: string; onChoose: () => void }) {
  return (
    <Box
      component="label"
      sx={{
        width: 118,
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
      <Box component="img" src={picture.src} alt="" sx={{ width: "100%", height: 70, objectFit: "cover", borderRadius: "5px", display: "block" }} />
      <Typography component="span" sx={{ fontSize: 12, lineHeight: 1.3, fontWeight: checked ? 600 : 400 }}>
        {picture.name}
      </Typography>
    </Box>
  );
}

/** One image input: what it contributes, the pictures to choose from side by side, and what the chosen one is for. */
function Slot({ role, draft, session }: { role: string; draft: Draft; session: DemoSession }) {
  const pictures = picturesFor(role);
  const chosen = pictures.find((picture) => picture.id === draft.choices[role]);
  return (
    <Box component="section" aria-labelledby={`slot-${role}`} sx={card}>
      <Box sx={{ display: "flex", alignItems: "baseline", gap: 1, mb: 1 }}>
        <Typography id={`slot-${role}`} component="h3" sx={heading}>
          {role}
        </Typography>
        <Typography component="span" sx={quiet}>
          {ROLE_PURPOSE[role] ?? "Reference image"}
        </Typography>
      </Box>
      <Box role="radiogroup" aria-label={role} sx={{ display: "flex", flexWrap: "wrap", gap: 1 }}>
        {pictures.map((picture) => (
          <Choice key={picture.id} picture={picture} role={role} checked={picture.id === chosen?.id} onChoose={() => session.choose(role, picture.id)} />
        ))}
      </Box>
      <Typography sx={{ ...quiet, mt: 1, color: chosen ? "text.primary" : "warning.main" }}>{chosen ? `${chosen.name}: ${chosen.purpose}` : "Choose an image"}</Typography>
    </Box>
  );
}

/** The workflow's steps in the order they act, a missing one marked as such. */
function Steps({ draft }: { draft: Draft }) {
  return (
    <Box component="ol" aria-label="Order of steps" sx={{ display: "flex", flexWrap: "wrap", gap: 0.75, m: 0, p: 0, listStyle: "none" }}>
      {draft.steps.map((each, index) => (
        <Box
          component="li"
          key={index}
          sx={{
            display: "flex",
            alignItems: "center",
            gap: 0.75,
            "&:not(:last-of-type)::after": { content: '"→"', color: "text.secondary" },
          }}
        >
          <Box
            component="span"
            sx={{
              px: 1,
              py: "3px",
              borderRadius: "6px",
              fontSize: 12.5,
              border: `1px solid ${each.known ? "#3A3F47" : "rgba(242,182,90,.6)"}`,
              color: each.known ? "text.primary" : "warning.main",
              bgcolor: each.known ? "#1C1F24" : "rgba(242,182,90,.08)",
            }}
          >
            {each.title}
            {each.known ? "" : " (missing)"}
          </Box>
        </Box>
      ))}
    </Box>
  );
}

/** Steps the demo lacks, apart from the empty image slots, with what it has instead. Nothing is replaced for the operator. */
function Missing({ draft }: { draft: Draft }) {
  const missing = missingSteps(draft);
  if (missing.length === 0) return null;
  return (
    <Alert severity="warning" role="group" aria-label="Missing from the demo" sx={{ alignItems: "flex-start" }}>
      <Typography sx={{ ...heading, mb: 0.5 }}>{missing.length === 1 ? "A step this workflow needs is missing" : "Steps this workflow needs are missing"}</Typography>
      <Box component="ul" sx={{ m: 0, pl: 2.25 }}>
        {missing.map((each, index) => (
          <Typography component="li" key={index} sx={{ fontSize: 13 }}>
            {`${each.type} is not available in this demo. Available instead: ${alternativesFor(each.type).join(", ")}.`}
          </Typography>
        ))}
      </Box>
      <Typography sx={{ ...quiet, mt: 0.5 }}>Nothing is swapped in for you. Change the step in your workflow file, then bring the file in again.</Typography>
    </Alert>
  );
}

function Controls({ draft, session }: { draft: Draft; session: DemoSession }) {
  const seedFixed = draft.seedPolicy === "fixed";
  return (
    <Box component="section" aria-labelledby="controls-heading" sx={{ ...card, display: "flex", flexDirection: "column", gap: 1.5 }}>
      <Typography id="controls-heading" component="h3" sx={heading}>
        Settings
      </Typography>
      {draft.grain !== null && (
        <TextField
          size="small"
          type="number"
          label="Film grain strength"
          value={draft.grain}
          onChange={(event) => session.setGrain(event.target.value)}
          error={!grainValid(draft.grain)}
          helperText={grainValid(draft.grain) ? "0 is none, 1 is heavy" : "Use a number from 0 to 1"}
          slotProps={{ htmlInput: { min: 0, max: 1, step: 0.05 } }}
        />
      )}
      <Box>
        <RadioGroup
          row
          aria-label="Seed"
          value={draft.seedPolicy}
          onChange={(event) => session.setSeedPolicy(event.target.value as SeedPolicy)}
        >
          <FormControlLabel value="fixed" control={<Radio size="small" />} label={<Typography sx={{ fontSize: 13 }}>Use this seed</Typography>} />
          <FormControlLabel value="random" control={<Radio size="small" />} label={<Typography sx={{ fontSize: 13 }}>Random draw each render</Typography>} />
        </RadioGroup>
        <TextField
          size="small"
          type="number"
          label="Seed value"
          value={draft.seed}
          disabled={!seedFixed}
          onChange={(event) => session.setSeed(event.target.value)}
          error={seedFixed && !/^\d+$/.test(draft.seed.trim())}
          helperText={seedFixed ? "Zero is a seed like any other" : undefined}
          slotProps={{ htmlInput: { min: 0, step: 1 } }}
          sx={{ mt: 0.5 }}
        />
      </Box>
    </Box>
  );
}

/** What the draft would use, and the one thing to do next, side by side with the facts it depends on. */
function Review({ draft }: { draft: Draft }) {
  const open = needs(draft);
  const purposeOf = (role: string, id: string) => picturesFor(role).find((picture) => picture.id === id)?.purpose ?? "";
  const settings = [
    ...(draft.grain === null ? [] : [{ name: "Film grain", value: draft.grain }]),
    { name: "Seed", value: draft.seedPolicy === "fixed" ? draft.seed : "Drawn again for each render" },
    { name: "Seed applied at", value: draft.seedLocation ?? "Not identified in this file" },
  ];
  return (
    <>
      <Summary config={reviewOf(draft, purposeOf)} settings={settings} brief />
      <Box role="status" sx={{ ...card, borderColor: open.length === 0 ? "rgba(107,214,168,.45)" : "#2A2E35" }}>
        <Typography sx={{ ...heading, color: open.length === 0 ? "success.main" : "text.primary" }}>{open.length === 0 ? "Ready to review" : `Next: ${open[0]}`}</Typography>
        <Typography sx={quiet}>
          {open.length === 0 ? "Every input is set. Approving a render is not part of this demo yet." : open.length === 1 ? "Then the draft is ready to review." : `${open.length - 1} more after that.`}
        </Typography>
      </Box>
    </>
  );
}

/** The exact steps and image identities behind the draft, for anyone who needs them. */
function Identities({ draft }: { draft: Draft }) {
  return (
    <Disclosure label="Workflow details">
      <Box component="ul" aria-label="Steps and identities" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: 0.5 }}>
        {draft.steps.map((each, index) => (
          <Typography component="li" key={index} sx={{ fontSize: 12.5 }}>
            {each.title}{" "}
            <Box component="span" sx={{ fontFamily: "'JetBrains Mono', ui-monospace, Menlo, monospace", fontSize: 11.5, color: "text.secondary" }}>
              {each.type}
              {each.type === "LoadImage" && draft.choices[each.title] !== undefined ? ` · ${draft.choices[each.title]}` : ""}
            </Box>
          </Typography>
        ))}
        {draft.fileName !== null && <Typography sx={quiet}>{`From file ${draft.fileName}`}</Typography>}
      </Box>
    </Disclosure>
  );
}

/** The ways to start a draft that need no conversation: a workflow file, or the ready-made three-image workflow. */
function Starters({ session, onProblem, compact }: { session: DemoSession; onProblem: (problem: string | null) => void; compact: boolean }) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <Box sx={{ display: "flex", flexWrap: "wrap", gap: 1 }}>
      <Box
        component="input"
        ref={input}
        type="file"
        accept=".json,application/json"
        aria-label="Workflow file"
        aria-hidden
        tabIndex={-1}
        sx={hidden}
        onChange={(event: React.ChangeEvent<HTMLInputElement>) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (!file) return;
          void file.text().then((text) => {
            const made = draftFromWorkflow(text, file.name);
            if (typeof made === "string") onProblem(made);
            else {
              onProblem(null);
              session.setDraft(made);
            }
          });
        }}
      />
      <Button variant={compact ? "outlined" : "contained"} color={compact ? "inherit" : "primary"} size="small" onClick={() => input.current?.click()}>
        {compact ? "Use a different workflow file" : "Use a workflow file"}
      </Button>
      {!compact && (
        <Button
          variant="outlined"
          color="inherit"
          size="small"
          onClick={() => {
            onProblem(null);
            session.prepareExample();
          }}
        >
          Start with three images and film grain
        </Button>
      )}
      {compact && (
        <Button size="small" color="inherit" onClick={() => session.setDraft(null)} sx={{ color: "text.secondary" }}>
          Clear draft
        </Button>
      )}
    </Box>
  );
}

function DraftView({ draft, session }: { draft: Draft; session: DemoSession }) {
  return (
    <Box sx={{ display: "flex", flexWrap: "wrap", gap: 2.5, alignItems: "flex-start" }}>
      <Box sx={{ flex: "1 1 380px", minWidth: 0, display: "flex", flexDirection: "column", gap: 1.5 }}>
        <Steps draft={draft} />
        <Missing draft={draft} />
        {draft.roles.map((role) => (
          <Slot key={role} role={role} draft={draft} session={session} />
        ))}
        {draft.roles.length === 0 && <Typography sx={quiet}>This workflow takes no images.</Typography>}
      </Box>
      <Box sx={{ flex: "0 0 300px", maxWidth: "100%", display: "flex", flexDirection: "column", gap: 1.5 }}>
        <Review draft={draft} />
        {draft.expected && (
          <Box component="figure" sx={{ ...card, m: 0, p: 1 }}>
            <Box component="img" src={expectedOutput} alt="Expected output of this workflow" sx={{ width: "100%", borderRadius: "6px", display: "block" }} />
            <Typography component="figcaption" sx={{ ...quiet, p: "6px 4px 2px" }}>
              Expected output: the layout of your Composition, in your Palette, under film grain.
            </Typography>
          </Box>
        )}
        <Controls draft={draft} session={session} />
        <Identities draft={draft} />
      </Box>
    </Box>
  );
}

/**
 * Main's working place in the demo: start a draft from the conversation, a workflow file or the ready-made workflow, choose an
 * image for each input and set grain and the seed. Every edit is kept as it is made. Nothing here starts a render.
 */
export function PrepareMain() {
  const session = useSession();
  const draft = useSyncExternalStore(session.subscribe, session.draft);
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <Box sx={{ p: 3, display: "flex", flexDirection: "column", gap: 2 }}>
      <Box sx={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: 1 }}>
        <Typography component="h2" sx={{ fontSize: 16, fontWeight: 600 }}>
          {draft ? "Next version" : "What should this workflow do?"}
        </Typography>
        {draft && <Starters session={session} onProblem={setProblem} compact />}
      </Box>
      {problem && <Alert severity="error">{problem}</Alert>}
      {draft ? (
        <DraftView draft={draft} session={session} />
      ) : (
        <Box sx={{ ...card, display: "flex", flexDirection: "column", gap: 1.5, maxWidth: 560 }}>
          <Typography sx={{ fontSize: 13.5 }}>
            Describe it in the conversation, or begin here without it. Either way you choose the images and settings yourself.
          </Typography>
          <Starters session={session} onProblem={setProblem} compact={false} />
        </Box>
      )}
    </Box>
  );
}

/** How the demo presents Main: its name, its working place and the description the composer can be filled with. */
export const demoMainPresentation: MainPresentation = {
  name: "Main",
  workingLabel: "Next version",
  Workbench: PrepareMain,
  example: { label: "Use the example description", text: EXAMPLE_DESCRIPTION },
};
