import { createContext } from "react";

/** The part of the browser's EventSource that the studio uses, so tests can supply a controllable stream. */
export interface EventStreamLike {
  addEventListener(name: string, listener: (event: MessageEvent<string>) => void): void;
  close(): void;
}

export type OpenEventStream = (url: string) => EventStreamLike;

/** How the workspace opens the project event stream; null when the page has no event stream to open. */
export const EventsContext = createContext<OpenEventStream | null>(null);
