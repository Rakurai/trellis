import { createContext, useContext, useSyncExternalStore } from "react";

/**
 * The text an operator has typed into a branch's composer and not sent, kept by branch so moving between branches and back
 * finds each as it was left. Anything that writes it, such as "Explore from here", reaches a composer already on screen.
 */
export interface UnsentStore {
  read(branch: string): string;
  write(branch: string, text: string): void;
  subscribe(listener: () => void): () => void;
}

export const UnsentContext = createContext<UnsentStore | null>(null);

/** A store held in memory for as long as the composition that made it. */
export function createUnsentStore(): UnsentStore {
  const texts = new Map<string, string>();
  const listeners = new Set<() => void>();
  return {
    read: (branch) => texts.get(branch) ?? "",
    write: (branch, text) => {
      if (text === "") texts.delete(branch);
      else texts.set(branch, text);
      listeners.forEach((listener) => listener());
    },
    subscribe: (listener) => {
      listeners.add(listener);
      return () => void listeners.delete(listener);
    },
  };
}

export function useUnsentStore(): UnsentStore {
  const store = useContext(UnsentContext);
  if (!store) throw new Error("The composer needs an unsent-text store above it.");
  return store;
}

/** The composer text of `branch` and the way to change it. */
export function useUnsent(branch: string): [string, (text: string) => void] {
  const store = useUnsentStore();
  const text = useSyncExternalStore(store.subscribe, () => store.read(branch));
  return [text, (next) => store.write(branch, next)];
}
