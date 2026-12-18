import { createContext, useContext, type ComponentType } from "react";

/**
 * How a composition presents Main's working place, supplied through `App` like `projects` and `iterations`. Where one is supplied the
 * workspace calls the place by its name, offers it in the sidebar under that name, keeps raw records and evaluation vocabulary
 * behind disclosures and shows `Workbench` in place of the references and the proposal. Left out, the ordinary Integration
 * workspace stays exactly as it is. Once Main holds a revision, a result's acceptance says whether Main came from it or the result is
 * retained, in place of the studio's refusal.
 */
export interface MainPresentation {
  /** What the conversation, the way back from a result and the place's own heading call Main's working place. */
  name: string;
  /** The sidebar entry that opens the working place. */
  workingLabel: string;
  /** The working place's body, in place of the references and the proposal. */
  Workbench: ComponentType;
  /** Shown above a result, when supplied: a way to move between the project's results without leaving it. `current` is the open result's id. */
  Results?: ComponentType<{ current: string }>;
  /** Shown with the result's assessment, when supplied: the ways to ask for a measurement of that result. `attemptId` is the open result's. */
  Measure?: ComponentType<{ attemptId: string }>;
  /** Shown beside the composer, when supplied: a ready-made message the composition offers, to be sent as it stands. `onUse` fills the composer with it. */
  Suggestion?: ComponentType<{ onUse: (text: string) => void }>;
}

export const MainPresentationContext = createContext<MainPresentation | null>(null);

/** The supplied presentation, or null for the ordinary workspace. */
export function useMainPresentation(): MainPresentation | null {
  return useContext(MainPresentationContext);
}
