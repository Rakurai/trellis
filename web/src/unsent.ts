import { createContext, useCallback, useContext, useState } from "react";

/**
 * The text an operator has typed into a branch's composer and not sent, kept by branch so moving between branches and back
 * finds each as it was left. A composition supplies the store above the app; without one a composer keeps its text only while
 * it is on screen.
 */
export interface UnsentStore {
  read(branch: string): string;
  write(branch: string, text: string): void;
}

export const UnsentContext = createContext<UnsentStore | null>(null);

/** A store held in memory for as long as the composition that made it. */
export function createUnsentStore(): UnsentStore {
  const texts = new Map<string, string>();
  return { read: (branch) => texts.get(branch) ?? "", write: (branch, text) => void (text === "" ? texts.delete(branch) : texts.set(branch, text)) };
}

/** The composer text of `branch` and the way to change it; the component using it is keyed by branch. */
export function useUnsent(branch: string): [string, (text: string) => void] {
  const store = useContext(UnsentContext);
  const [text, setText] = useState(() => store?.read(branch) ?? "");
  const write = useCallback(
    (next: string) => {
      store?.write(branch, next);
      setText(next);
    },
    [store, branch],
  );
  return [text, write];
}
