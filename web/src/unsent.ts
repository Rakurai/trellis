import { createContext, useCallback, useContext, useState } from "react";

/**
 * The text an operator has typed into a conversation's composer and not sent, kept by conversation so moving between Main and a fork
 * and back finds each as it was left. A composition supplies the store above the app; without one a composer keeps its text only
 * while it is on screen, as it always has.
 */
export interface UnsentStore {
  read(thread: string): string;
  write(thread: string, text: string): void;
}

export const UnsentContext = createContext<UnsentStore | null>(null);

/** A store held in memory for as long as the composition that made it. */
export function createUnsentStore(): UnsentStore {
  const texts = new Map<string, string>();
  return { read: (thread) => texts.get(thread) ?? "", write: (thread, text) => void (text === "" ? texts.delete(thread) : texts.set(thread, text)) };
}

/** The composer text of `thread` and the way to change it, kept in the supplied store when there is one. */
export function useUnsent(thread: string): [string, (text: string) => void] {
  const store = useContext(UnsentContext);
  const [text, setText] = useState(() => store?.read(thread) ?? "");
  const write = useCallback(
    (next: string) => {
      store?.write(thread, next);
      setText(next);
    },
    [store, thread],
  );
  return [text, write];
}
