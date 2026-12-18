import { SettingsControls, type ImageInput } from "../MainDraft";
import { type Draft, dependentSteps, grainValid, SAMPLERS, seedValid } from "./draft";
import { picturesFor } from "./pictures";
import type { DemoSession } from "./session";

/** What each input role asks of its image, in the words an operator would use. */
const ROLE_PURPOSE: Record<string, string> = {
  Composition: "Sets the layout and framing",
  Palette: "Sets the colours",
  Texture: "Sets the surface and grain feel",
};

/**
 * The draft's image inputs as the reusable controls take them. An input that has processing depending on it can be removed, which
 * is not the same as choosing another image: removal takes the input and that processing out of the workflow.
 */
export function inputsOf(draft: Draft, session: DemoSession, removable = false): ImageInput[] {
  const waiting = draft.drop;
  return draft.roles
    .filter((role) => !waiting.includes(role))
    .map((role) => ({
      role,
      purpose: ROLE_PURPOSE[role] ?? "Reference image",
      pictures: picturesFor(role),
      chosen: draft.choices[role],
      remove: removable && dependentSteps(draft, role).length > 0 ? { label: `Remove ${role}`, onRemove: () => session.setRemoval(role, true) } : undefined,
    }));
}

/** The draft's settings as the reusable controls take them, each edit kept as it is made. */
export function DraftSettings({ draft, session, compact = false }: { draft: Draft; session: DemoSession; compact?: boolean }) {
  return (
    <SettingsControls
      compact={compact}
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
  );
}
