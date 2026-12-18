import { createContext, useContext, type ComponentType } from "react";
import type { ForkView } from "./forkQueries";

/** How a composition presents an Integration: a review beside current Main, at its own address, apart from Main and the forks. */
export interface IntegrationPresentation {
  /** The words that head the conversation beside it, and the page. */
  title: (integrationId: string) => string;
  /** The sidebar's entries for the project's integrations; `openId` is the one on screen. */
  List: ComponentType<{ openId: string | undefined }>;
  /** The page's body. */
  Body: ComponentType<{ integrationId: string }>;
  /** What the conversation beside the page holds. */
  Notes: ComponentType<{ integrationId: string }>;
  /** Shown in a Main revision, when supplied: where the revision came from beyond its source result. `number` is the revision. */
  Revision: ComponentType<{ number: number }>;
}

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
  /** A fork's body, when supplied, in place of the inherited proposal, outputs and reference bindings. The fork's title and rename stay. */
  Fork?: ComponentType<{ fork: ForkView }>;
  /** A result named in words for the fork list, a fork's origin link and the conversation divider, in place of its identifier. */
  resultName?: (attemptId: string) => string;
  /** Integration reviews, when supplied, at `/integrations/<id>`. */
  integrations?: IntegrationPresentation;
}

export const MainPresentationContext = createContext<MainPresentation | null>(null);

/** The supplied presentation, or null for the ordinary workspace. */
export function useMainPresentation(): MainPresentation | null {
  return useContext(MainPresentationContext);
}
