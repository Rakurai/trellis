import { Alert, Box, Button, FormControlLabel, Link, Radio, RadioGroup, TextField, Typography } from "@mui/material";
import { createContext, Fragment, useContext, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { Link as RouterLink, useNavigate } from "react-router-dom";
import { Disclosure } from "../Disclosure";
import type { MainPresentation } from "../mainPresentation";
import {
  alternativesFor,
  type Draft,
  draftFromWorkflow,
  EXAMPLE_DESCRIPTION,
  grainValid,
  missingSteps,
  needs,
  reviewOf,
  SAMPLERS,
  samplerLabel,
  type SeedPolicy,
} from "./draft";
import { type DemoPicture, illustrate, picturesFor } from "./pictures";
import type { DemoSession, ResultEntry } from "./session";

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
        width: 104,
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
      <Box component="img" src={picture.src} alt="" sx={{ width: "100%", height: 58, objectFit: "cover", borderRadius: "5px", display: "block" }} />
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
    <Box component="section" aria-labelledby={`slot-${role}`} sx={{ ...card, p: 1.5 }}>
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
      <Box sx={{ display: "flex", flexWrap: "wrap", gap: 1.5 }}>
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
            sx={{ flex: "1 1 150px" }}
          />
        )}
        <TextField
          select
          size="small"
          label="Sampler"
          value={draft.sampler}
          onChange={(event) => session.setSampler(event.target.value)}
          slotProps={{ select: { native: true } }}
          helperText="How the picture is worked out"
          sx={{ flex: "1 1 150px" }}
        >
          {SAMPLERS.map((each) => (
            <option key={each.value} value={each.value}>
              {each.label}
            </option>
          ))}
        </TextField>
      </Box>
      <Box>
        <RadioGroup row aria-label="Seed" value={draft.seedPolicy} onChange={(event) => session.setSeedPolicy(event.target.value as SeedPolicy)}>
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
          sx={{ mt: 0.5, width: 190 }}
        />
      </Box>
    </Box>
  );
}

/** The picture the choices would draw, as they stand. Once the draft has been approved as it is, the result holds that picture instead. */
function Preview({ draft, approved }: { draft: Draft; approved: ResultEntry | null }) {
  const { Composition, Palette, Texture } = draft.choices;
  const grain = draft.grain !== null && grainValid(draft.grain) ? Number(draft.grain) : 0;
  const picture = useMemo(() => illustrate({ composition: Composition, palette: Palette, texture: Texture, grain }), [Composition, Palette, Texture, grain]);
  if (!draft.expected) return null;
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
      <Box component="img" src={picture} alt="Expected output of this workflow" sx={{ width: "100%", borderRadius: "6px", display: "block" }} />
      <Typography component="figcaption" sx={{ ...quiet, p: "5px 4px 1px", fontSize: 12 }}>
        Expected output: your Composition's layout in your Palette, with your Texture and film grain.
      </Typography>
    </Box>
  );
}

/** What the draft would use, the cost, and the one thing to do next, together: the approval is here, beside the number of renders. */
function Review({ draft, session, approved }: { draft: Draft; session: DemoSession; approved: ResultEntry | null }) {
  const navigate = useNavigate();
  const open = needs(draft);
  const purposeOf = (role: string, id: string) => picturesFor(role).find((picture) => picture.id === id)?.purpose ?? "";
  const config = reviewOf(draft, purposeOf);
  const settings = [
    ...(draft.grain === null ? [] : [{ name: "Film grain", value: draft.grain }]),
    { name: "Seed", value: draft.seedPolicy === "fixed" ? draft.seed : "Drawn again for each render" },
    { name: "Sampler", value: samplerLabel(draft.sampler) },
  ];
  return (
    <Box component="section" aria-label="What this version will run" sx={{ ...card, display: "flex", flexDirection: "column", gap: 1, p: 1.5, borderColor: open.length === 0 ? "rgba(107,214,168,.45)" : "#2A2E35" }}>
      <Typography component="h3" sx={heading}>
        What this version will run
      </Typography>
      <Box component="dl" aria-label="Images" sx={{ m: 0, display: "grid", gridTemplateColumns: "auto 1fr", columnGap: 1.25, rowGap: 0.25, fontSize: 12.5 }}>
        {config.bindings?.map((binding) => (
          <Fragment key={binding.slot}>
            <Box component="dt" sx={{ color: "text.secondary" }}>
              {binding.slot}
            </Box>
            <Box component="dd" sx={{ m: 0 }}>
              {binding.purpose}
            </Box>
          </Fragment>
        ))}
        {open.length > 0 && config.bindings?.length === 0 && <Typography sx={{ ...quiet, gridColumn: "1 / -1" }}>No images chosen yet</Typography>}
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
      <Box sx={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 1, pt: 0.5, borderTop: "1px solid #2A2E35" }}>
        <Typography sx={{ fontSize: 13, fontWeight: 600 }}>{`Cost: ${config.budget.output_count} render (simulated)`}</Typography>
        {approved ? (
          <Link component={RouterLink} to={approved.link} sx={{ fontSize: 13 }}>
            {`Approved as ${approved.label}`}
          </Link>
        ) : open.length === 0 ? (
          <Button
            variant="contained"
            size="small"
            onClick={() => {
              const link = session.approve();
              if (link) void navigate(link);
            }}
          >
            Approve this version
          </Button>
        ) : (
          <Typography role="status" sx={{ ...quiet, textAlign: "right", color: "warning.main" }}>{`Next: ${open[0]}`}</Typography>
        )}
      </Box>
      <Typography sx={{ ...quiet, fontSize: 12 }}>{open.length === 0 && !approved ? "Simulated here: nothing leaves this browser tab. Changing anything needs a fresh approval." : "The approval is one simulated render with one output."}</Typography>
    </Box>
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
        <Typography sx={quiet}>{`Seed applied at ${draft.seedLocation ?? "a step this file does not identify"}`}</Typography>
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

/** The three images as parallel inputs to one generation: side by side in meaning, none feeding another. */
function Inputs({ draft, session }: { draft: Draft; session: DemoSession }) {
  return (
    <Box component="section" aria-label="Image inputs" sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
      {draft.roles.length > 0 && (
        <Typography sx={quiet}>{`${draft.roles.length === 1 ? "This image shapes" : "These images each shape"} one result, together with the settings below.`}</Typography>
      )}
      {draft.roles.map((role) => (
        <Slot key={role} role={role} draft={draft} session={session} />
      ))}
      {draft.roles.length === 0 && <Typography sx={quiet}>This workflow takes no images.</Typography>}
    </Box>
  );
}

function DraftView({ draft, session }: { draft: Draft; session: DemoSession }) {
  const approved = useSyncExternalStore(session.subscribe, () => session.approvedAs());
  return (
    <Box sx={{ display: "flex", flexWrap: "wrap", gap: 2, alignItems: "flex-start" }}>
      <Box sx={{ flex: "1 1 360px", minWidth: 0, display: "flex", flexDirection: "column", gap: 1.25 }}>
        <Missing draft={draft} />
        <Inputs draft={draft} session={session} />
        <Controls draft={draft} session={session} />
      </Box>
      <Box sx={{ flex: "0 0 320px", maxWidth: "100%", display: "flex", flexDirection: "column", gap: 1.25 }}>
        <Preview draft={draft} approved={approved} />
        <Review draft={draft} session={session} approved={approved} />
        <Identities draft={draft} />
      </Box>
    </Box>
  );
}

/**
 * Every result of the project as a link to its page, and on Main what differs between the last two. The result open on its own page
 * is a plain label with no picture, so its picture is not repeated beside the large one.
 */
function ResultsStrip({ session, current }: { session: DemoSession; current?: string }) {
  const results = useSyncExternalStore(session.subscribe, session.results);
  const compared = useSyncExternalStore(session.subscribe, () => session.comparison());
  if (results.length === 0) return null;
  return (
    <Box component="section" aria-label="Results" sx={{ ...card, p: 1.25, display: "flex", flexDirection: "column", gap: 1, mt: current === undefined ? 0 : 1.5 }}>
      <Box component="ul" aria-label="Results so far" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexWrap: "wrap", gap: 1 }}>
        {results.map((result) => {
          const open = result.id === current;
          return (
            <Box component="li" key={result.id}>
              <Link
                component={RouterLink}
                to={result.link}
                underline="none"
                aria-current={open ? "page" : undefined}
                sx={{
                  display: "flex",
                  alignItems: "center",
                  gap: 1,
                  p: open ? "7px 10px" : "4px 8px 4px 4px",
                  minHeight: 43,
                  borderRadius: "7px",
                  border: `1px solid ${open ? ACCENT : "#2A2E35"}`,
                  bgcolor: open ? "rgba(122,167,255,.08)" : "transparent",
                  color: "text.primary",
                  "&:hover": { bgcolor: "#22262D" },
                }}
              >
                {!open && <Box component="img" src={result.picture} alt="" sx={{ width: 56, height: 35, objectFit: "cover", borderRadius: "4px", display: "block" }} />}
                <Box component="span" sx={{ display: "flex", flexDirection: "column", lineHeight: 1.25 }}>
                  <Box component="span" sx={{ fontSize: 12.5, fontWeight: 600 }}>
                    {result.label}
                  </Box>
                  {result.accepted && (
                    <Box component="span" sx={{ fontSize: 11.5, color: "success.main" }}>
                      Main 1
                    </Box>
                  )}
                </Box>
              </Link>
            </Box>
          );
        })}
      </Box>
      {compared && current === undefined && (
        <Typography sx={{ ...quiet, fontSize: 12.5 }}>
          <Box component="span" sx={{ color: "text.primary", fontWeight: 600 }}>{`${compared.earlier.label} and ${compared.latest.label}: `}</Box>
          {compared.differences.length === 0 ? "nothing differs" : compared.differences.join(" · ")}
        </Typography>
      )}
    </Box>
  );
}

/** The strip above an open result. */
function ResultsAbove({ current }: { current: string }) {
  return <ResultsStrip session={useSession()} current={current} />;
}

/**
 * Main's working place in the demo: start a draft from the conversation, a workflow file or the ready-made workflow, choose an
 * image for each input, set grain, sampler and seed, and approve the result once it is ready. Results so far sit above the draft.
 * Every edit is kept as it is made.
 */
export function PrepareMain() {
  const session = useSession();
  const draft = useSyncExternalStore(session.subscribe, session.draft);
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <Box sx={{ p: 2.5, display: "flex", flexDirection: "column", gap: 1.5 }}>
      <Box sx={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: 1 }}>
        <Typography component="h2" sx={{ fontSize: 16, fontWeight: 600 }}>
          {draft ? "Next version" : "What should this workflow do?"}
        </Typography>
        {draft && <Starters session={session} onProblem={setProblem} compact />}
      </Box>
      {problem && <Alert severity="error">{problem}</Alert>}
      <ResultsStrip session={session} />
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
  Results: ResultsAbove,
  example: { label: "Use the example description", text: EXAMPLE_DESCRIPTION },
};
