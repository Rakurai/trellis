import { createContext, useContext } from "react";
import type { DemoSession } from "./session";

/** The session the workbench edits. The demo entry provides it above the real app. */
export const DemoSessionContext = createContext<DemoSession | null>(null);

export function useSession(): DemoSession {
  const session = useContext(DemoSessionContext);
  if (!session) throw new Error("The demo workbench needs the demo session.");
  return session;
}
