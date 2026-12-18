import { Alert, Box, Button, Typography } from "@mui/material";
import { createContext, useContext, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { useNavigate } from "react-router-dom";
import { DraftLayout, DraftPreview, DraftReview, ImageInputs, type ImageInput, SettingsControls, WorkflowDetails, card, hidden, quiet } from "../MainDraft";
import type { MainPresentation } from "../mainPresentation";
import { ResultsStrip } from "../MainResults";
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
  seedValid,
} from "./draft";
import { illustrate, picturesFor } from "./pictures";
import type { DemoSession } from "./session";

/** The session the workbench edits. The demo entry provides it above the real app. */
export const DemoSessionContext = createContext<DemoSession | null>(null);

const heading = { fontSize: 13.5, fontWeight: 600 } as const;

/** What each input role asks of its image, in the words an operator would use. */
const ROLE_PURPOSE: Record<string, string> = {
  Composition: "Sets the layout and framing",
  Palette: "Sets the colours",
  Texture: "Sets the surface and grain feel",
};

function useSession(): DemoSession {
  const session = useContext(DemoSessionContext);
  if (!session) throw new Error("The demo workbench needs the demo session.");
  return session;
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

/** The demo's draft as the reusable controls take it: its choosing column, and the picture, review and details beside it. */
function DraftView({ draft, session }: { draft: Draft; session: DemoSession }) {
  const approved = useSyncExternalStore(session.subscribe, () => session.approvedAs());
  const navigate = useNavigate();
  const { Composition, Palette, Texture } = draft.choices;
  const grain = draft.grain !== null && grainValid(draft.grain) ? Number(draft.grain) : 0;
  const picture = useMemo(() => illustrate({ composition: Composition, palette: Palette, texture: Texture, grain }), [Composition, Palette, Texture, grain]);
  const inputs: ImageInput[] = draft.roles.map((role) => ({ role, purpose: ROLE_PURPOSE[role] ?? "Reference image", pictures: picturesFor(role), chosen: draft.choices[role] }));
  const open = needs(draft);
  const config = reviewOf(draft, (role, id) => picturesFor(role).find((each) => each.id === id)?.purpose ?? "");
  const destination = approved && { label: approved.label, link: approved.link };
  return (
    <DraftLayout
      choosing={
        <>
          <Missing draft={draft} />
          <ImageInputs inputs={inputs} onChoose={session.choose.bind(session)} />
          <SettingsControls
            grain={draft.grain}
            grainValid={draft.grain === null || grainValid(draft.grain)}
            sampler={draft.sampler}
            samplers={SAMPLERS}
            seedPolicy={draft.seedPolicy}
            seed={draft.seed}
            seedValid={seedValid(draft)}
            onGrain={session.setGrain.bind(session)}
            onSampler={session.setSampler.bind(session)}
            onSeedPolicy={session.setSeedPolicy.bind(session)}
            onSeed={session.setSeed.bind(session)}
          />
        </>
      }
      summary={
        <>
          {draft.expected && <DraftPreview src={picture} approved={destination} />}
          <DraftReview
            bindings={(config.bindings ?? []).map((binding) => ({ slot: binding.slot, purpose: binding.purpose ?? "" }))}
            settings={[
              ...(draft.grain === null ? [] : [{ name: "Film grain", value: draft.grain }]),
              { name: "Seed", value: draft.seedPolicy === "fixed" ? draft.seed : "Drawn again for each render" },
              { name: "Sampler", value: samplerLabel(draft.sampler) },
            ]}
            cost={`Cost: ${config.budget.output_count} render (simulated)`}
            next={open[0] ?? null}
            approved={destination}
            note={open.length === 0 && !approved ? "Simulated here: nothing leaves this browser tab. Changing anything needs a fresh approval." : "The approval is one simulated render with one output."}
            onApprove={() => {
              const link = session.approve();
              if (link) void navigate(link);
            }}
          />
          <WorkflowDetails
            steps={draft.steps.map((each) => ({
              title: each.title,
              detail: `${each.type}${each.type === "LoadImage" && draft.choices[each.title] !== undefined ? ` · ${draft.choices[each.title]}` : ""}`,
            }))}
            notes={[`Seed applied at ${draft.seedLocation ?? "a step this file does not identify"}`, ...(draft.fileName === null ? [] : [`From file ${draft.fileName}`])]}
          />
        </>
      }
    />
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

/** The project's results as the reusable strip lists them: the one Main came from is marked, and once Main has a revision the others are marked as retained. */
function ResultsOfProject({ session, current }: { session: DemoSession; current?: string }) {
  const results = useSyncExternalStore(session.subscribe, session.results);
  const compared = useSyncExternalStore(session.subscribe, () => session.comparison());
  const mainHeld = results.some((result) => result.accepted);
  return (
    <ResultsStrip
      current={current}
      results={results.map((result) => ({
        id: result.id,
        label: result.label,
        link: result.link,
        picture: result.picture,
        tag: result.accepted ? { text: "Main 1", accepted: true } : mainHeld ? { text: "Retained", accepted: false } : null,
      }))}
      change={compared && current === undefined ? { earlier: compared.earlier.label, latest: compared.latest.label, differences: compared.differences } : null}
    />
  );
}

/** The strip above an open result. */
function ResultsAbove({ current }: { current: string }) {
  return <ResultsOfProject session={useSession()} current={current} />;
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
      <ResultsOfProject session={session} />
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
