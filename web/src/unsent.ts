import { useSyncExternalStore } from "react";

/** The message, uploads and drawer exclusions staged for exactly one project and branch. */
type Attachment = { id: string; name: string };
type PictureRef = { path:string; label:string };
type Staged = { pictures?:PictureRef[]; text: string; files: Attachment[]; excluded: string[] };
/** `failed` holds a refused message the operator can recover after typing something newer. */
type Unsent = Staged & { failed?: Staged; pending?: Staged; page?: string };
// A pending message from a previous page may have been accepted. Never replay it.
const page = crypto.randomUUID();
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

function staged(value: unknown): Staged | undefined {
  if (!value || typeof value !== "object" || !("text" in value) || typeof value.text !== "string" ||
      !("files" in value) || !Array.isArray(value.files)) return undefined;
  const excluded = "excluded" in value && Array.isArray(value.excluded)
    ? value.excluded.filter((path): path is string => typeof path === "string") : [];
  const pictures = "pictures" in value && Array.isArray(value.pictures)
    ? value.pictures.filter((p:unknown):p is PictureRef=>!!p && typeof p==="object" && "path" in p && typeof p.path==="string"
      && "label" in p && typeof p.label==="string") : undefined;
  return { text: value.text, files: value.files.filter(attachment), excluded, pictures };
}

function read(raw: string | null): Unsent {
  if (raw) {
    try {
      const value: unknown = JSON.parse(raw);
      const now = staged(value);
      if (now && value && typeof value === "object") {
        const failed = "failed" in value ? staged(value.failed) : undefined;
        const pending = "pending" in value ? staged(value.pending) : undefined;
        if (pending && (!("page" in value) || value.page !== page)) {
          return {...now, failed: failed ? merge(failed, pending) : pending};
        }
        return { ...now, failed, pending, page };
      }
    } catch {
      // Ignore corrupt browser storage.
    }
  }
  return { text: "", files: [], excluded: [] };
}

const idle = (now: Staged) => now.text === "" && !now.files.length && !now.excluded.length && !now.pictures;

/** Capture the original before the transient composer resets. Only the acknowledgement releases this copy. */
export function dispatched(now: Unsent, pictures: PictureRef[]): Unsent {
  const pending = {text: now.text, files: now.files, excluded: now.excluded, pictures};
  return {text:"", files:[], excluded:[], failed:now.failed, pending, page};
}

/** The earlier message ahead of the later one, without repeating an upload or exclusion. */
const merge = (first: Staged, second: Staged): Staged => ({
  text: [first.text, second.text].filter(Boolean).join("\n\n"),
  pictures: [...first.pictures ?? [], ...(second.pictures ?? []).filter(p => !first.pictures?.some(f => f.path === p.path))],
  files: [...first.files, ...second.files.filter(file => !first.files.some(f => f.id === file.id))],
  excluded: [...new Set([...first.excluded, ...second.excluded])],
});

/** A refused send returns to the composer if it is still empty. Otherwise it waits for explicit recovery beside newer typing. */
export function refused(now: Unsent): Unsent {
  const {pending, ...current} = now;
  if (!pending) return current;
  if (idle(current)) return {...pending, failed:current.failed};
  return {...current, failed:current.failed ? merge(current.failed, pending) : pending};
}

/** Put the failed message ahead of the current one. */
export function recovered(now: Unsent): Unsent {
  const { failed, ...current } = now;
  return failed ? {...merge(failed, current), pending:current.pending, page} : now;
}

/** An upload or send can settle after a switch. Update its original slot and notify any reopened composer. */
export function useUnsent(project: string, branch: string) {
  const key = "unsent:" + JSON.stringify([project, branch]);
  const snapshot = () => sessionStorage.getItem(key);
  const value = read(useSyncExternalStore(subscribe, snapshot));
  /** Apply an edit to the slot read now and return what it replaced. */
  const change = (edit: (now: Unsent) => Unsent): Unsent => {
    const before = read(snapshot());
    const next = edit(before);
    if (idle(next) && !next.failed && !next.pending) sessionStorage.removeItem(key);
    else sessionStorage.setItem(key, JSON.stringify(next));
    listeners.forEach(notify => notify());
    return before;
  };
  return { ...value, change };
}
