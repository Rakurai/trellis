import { Box, Button, Checkbox, Chip, FormControlLabel, Typography } from "@mui/material";
import { useMemo, useSyncExternalStore } from "react";
import { CurrentMain, PictureComparison } from "../MainCurrent";
import { DraftLayout, DraftPreview, DraftReview, ImageInputs, WorkflowDetails, card, quiet } from "../MainDraft";
import { type Draft, changed, changesOf, dependentSteps, needs, reviewOf, samplerLabel, seedValid, settle } from "./draft";
import { DraftSettings, inputsOf } from "./inputs";
import { pictureById, picturesFor } from "./pictures";
import { ResultsOfProject } from "./ProjectResults";
import { pictureOf } from "./results";
import type { DemoSession, MainNow } from "./session";

const heading = { fontSize: 13.5, fontWeight: 600 } as const;
const nameOf = (pictureId: string) => pictureById(pictureId)?.name ?? pictureId;

/** The picture the waiting change would draw, as a fixed seed would, or the demo's usual one where the seed is not fixed. */
function previewOf(draft: Draft): string {
  return pictureOf(draft, draft.seedPolicy === "fixed" && seedValid(draft) ? Number(draft.seed.trim()) : 3);
}

/** Inputs whose removal waits to be applied, each with the way back to keeping it. */
function Removals({ draft, session }: { draft: Draft; session: DemoSession }) {
  return (
    <>
      {(draft.drop ?? []).map((role) => {
        const goes = dependentSteps(draft, role).map((each) => each.title);
        return (
          <Box key={role} sx={{ ...card, p: 1.5, display: "flex", alignItems: "center", gap: 1.5, borderStyle: "dashed" }}>
            <Typography sx={{ fontSize: 13, flex: 1 }}>{`${role} will be removed${goes.length === 0 ? "" : `, with ${goes.join(", ")}`}. Nothing changes until you apply it.`}</Typography>
            <Button size="small" color="inherit" variant="outlined" onClick={() => session.setRemoval(role, false)} sx={{ textTransform: "none", flex: "none" }}>
              {`Keep ${role}`}
            </Button>
          </Box>
        );
      })}
    </>
  );
}

/**
 * Demo only: what the next run is scripted to do. It sits apart, small and marked, so it is never mistaken for something Studio
 * offers; each choice applies to the next run only and clears itself.
 */
function Simulation({ session }: { session: DemoSession }) {
  const script = useSyncExternalStore(session.subscribe, session.script);
  return (
    <Box component="section" aria-label="Demo simulation" sx={{ border: "1px dashed rgba(242,182,90,.45)", borderRadius: "8px", p: 1, display: "flex", flexDirection: "column" }}>
      <Chip label="Demo only" size="small" sx={{ alignSelf: "flex-start", height: 18, fontSize: 10.5, fontWeight: 700, letterSpacing: ".05em", textTransform: "uppercase", bgcolor: "rgba(242,182,90,.18)", color: "warning.main" }} />
      <FormControlLabel
        control={<Checkbox size="small" checked={script.fail} onChange={(event) => session.setScript("fail", event.target.checked)} sx={{ py: 0.25 }} />}
        label={<Typography sx={{ fontSize: 12 }}>Make the next run fail</Typography>}
      />
      <FormControlLabel
        control={<Checkbox size="small" checked={script.moved} onChange={(event) => session.setScript("moved", event.target.checked)} sx={{ py: 0.25 }} />}
        label={<Typography sx={{ fontSize: 12 }}>Main is moved by someone else during the next run</Typography>}
      />
    </Box>
  );
}

/** Main once it has a revision, as an operator uses it day to day: what it holds now, ways to change it and run it again, and every result so far. */
export function EstablishedWorkspace({ session, now }: { session: DemoSession; now: MainNow }) {
  const draft = useSyncExternalStore(session.subscribe, session.draft);
  const results = useSyncExternalStore(session.subscribe, session.results);
  const settled = useMemo(() => (draft ? settle(draft) : null), [draft]);
  const waiting = draft !== null && changed(now.basis, draft);
  const preview = useMemo(() => (waiting && settled ? previewOf(settled) : null), [waiting, settled]);
  if (!draft || !settled) return null;

  const changes = waiting ? changesOf(now.basis, draft, nameOf) : [];
  const next = needs(settled)[0] ?? null;
  const config = reviewOf(settled, (role, id) => picturesFor(role).find((each) => each.id === id)?.purpose ?? "");
  const moved = now.overtaken && waiting ? now.overtaken : null;
  const keptAs = moved ? results.find((each) => each.id === moved.result)?.label : undefined;

  return (
    <Box sx={{ p: 2.5, display: "flex", flexDirection: "column", gap: 1.5 }}>
      <Typography component="h2" sx={{ fontSize: 16, fontWeight: 600 }}>
        Next version
      </Typography>
      <DraftLayout
        choosing={
          <>
            <CurrentMain name={`Main revision ${now.revision}`} link={now.link} picture={now.picture} context={now.context} source={{ label: now.source.label, link: now.source.link }} />
            {now.starting && (
              <PictureComparison
                starting={{ src: now.starting.picture, name: `Starting picture, revision ${now.starting.revision}`, caption: `Starting picture · revision ${now.starting.revision}` }}
                current={{ src: now.picture, name: `Current picture, revision ${now.revision}`, caption: `Current picture · revision ${now.revision}` }}
                differences={now.differences}
              />
            )}
            <ResultsOfProject session={session} />
            <Typography component="h3" sx={{ ...heading, mt: 0.5 }}>
              Inputs and settings
            </Typography>
            <Removals draft={draft} session={session} />
            <ImageInputs inputs={inputsOf(draft, session, true)} onChoose={session.choose.bind(session)} />
            <DraftSettings draft={draft} session={session} />
          </>
        }
        summary={
          <>
            <Box component="section" aria-label="Next change" sx={{ ...card, p: 1.5, display: "flex", flexDirection: "column", gap: 1 }}>
              <Typography component="h3" sx={heading}>
                Direct the next version
              </Typography>
              <Box sx={{ display: "flex", flexWrap: "wrap", gap: 1 }}>
                <Button variant="contained" size="small" disabled={waiting} onClick={() => session.runAgain()}>
                  Run again
                </Button>
                <Button variant="outlined" color="inherit" size="small" onClick={() => session.setTint(!draft.tint)} sx={{ textTransform: "none" }}>
                  {draft.tint ? "Remove the red tint" : "Try a red tint"}
                </Button>
              </Box>
              {waiting && <Typography sx={{ ...quiet, fontSize: 12 }}>Apply or set aside the change below before running again.</Typography>}
            </Box>
            {waiting && (
              <>
                <DraftReview
                  changes={changes.length === 0 ? ["Use the settings as edited"] : changes}
                  bindings={(config.bindings ?? []).map((binding) => ({ slot: binding.slot, purpose: binding.purpose ?? "" }))}
                  settings={[
                    ...(settled.grain === null ? [] : [{ name: "Film grain", value: settled.grain }]),
                    { name: "Seed", value: settled.seedPolicy === "fixed" ? settled.seed : "Drawn again for each render" },
                    { name: "Sampler", value: samplerLabel(settled.sampler) },
                    ...(settled.tint ? [{ name: "Tint", value: "red" }] : []),
                  ]}
                  cost={`Runs: 1 render, then Main revision ${now.revision + 1} if it succeeds`}
                  next={next}
                  approved={null}
                  approveLabel="Apply and run"
                  notice={moved ? `Main moved from revision ${moved.base} to revision ${moved.now} while the last run was going. That run is kept${keptAs ? ` as ${keptAs}` : ""} and Main was not overwritten. This is a fresh review against revision ${moved.now}.` : undefined}
                  note="Simulated here: nothing leaves this browser tab. A failed run keeps its result and leaves Main as it is."
                  onApprove={() => session.applyAndRun()}
                />
                <Button size="small" color="inherit" onClick={() => session.discard()} sx={{ alignSelf: "flex-start", color: "text.secondary", textTransform: "none" }}>
                  Discard change
                </Button>
                {preview && <DraftPreview src={preview} approved={null} alt="Preview of the change" caption="Preview of the change. It has not been rendered." width={176} />}
              </>
            )}
            <WorkflowDetails
              steps={settled.steps.map((each) => ({ title: each.title, detail: each.type }))}
              notes={[`Main revision ${now.revision}`]}
            />
            <Simulation session={session} />
          </>
        }
      />
    </Box>
  );
}
