import { useSyncExternalStore } from "react";

/** The message and attachments staged for exactly one project and branch. */
type Attachment = { id: string; name: string };
type Unsent = { text: string; files: Attachment[] };
const listeners = new Set<() => void>();
const subscribe = (notify: () => void) => {
  listeners.add(notify);
  return () => { listeners.delete(notify); };
};

function attachment(value: unknown): value is Attachment {
  return !!value && typeof value === "object" &&
    "name" in value && typeof value.name === "string" &&
    "id" in value && typeof value.id === "string";
}

function read(raw: string | null): Unsent {
  if (raw) {
    try {
      const value: unknown = JSON.parse(raw);
      if (value && typeof value === "object" && "text" in value && typeof value.text === "string" &&
          "files" in value && Array.isArray(value.files)) {
        return { text: value.text, files: value.files.filter(attachment) };
      }
    } catch {
      // Ignore corrupt browser storage.
    }
  }
  return { text: "", files: [] };
}

/** An upload or send can settle after a switch. Update its original slot and notify any reopened composer. */
export function useUnsent(project: string, branch: string) {
  const key = "unsent:" + JSON.stringify([project, branch]);
  const snapshot = () => sessionStorage.getItem(key);
  const value = read(useSyncExternalStore(subscribe, snapshot));
  const change = (edit: (now: Unsent) => Unsent) => {
    const next = edit(read(snapshot()));
    if (next.text === "" && !next.files.length) sessionStorage.removeItem(key);
    else sessionStorage.setItem(key, JSON.stringify(next));
    listeners.forEach(notify => notify());
  };
  return { ...value, change };
}
