import { useSyncExternalStore } from "react";

/** The message, uploads and drawer exclusions staged for exactly one project and branch. */
type Attachment = { id: string; name: string; path?: string };
type PictureRef = import("./pictureData").PictureSource & { label: string };
function pictureRef(p: unknown): p is PictureRef {
  if (!p || typeof p !== "object" || !("kind" in p) ||
      !("path" in p) || typeof p.path !== "string" || !("label" in p) || typeof p.label !== "string") return false;
  if (p.kind === "preview") return "workspace" in p && typeof p.workspace === "string";
  if (!("change" in p) || typeof p.change !== "string") return false;
  return p.kind === "reference" || ((p.kind === "output" || p.kind === "late") && "run" in p && typeof p.run === "string");
}
type Staged = { pictures?: PictureRef[]; text: string; files: Attachment[]; excluded: string[] };
/** `failed` is the one parked message. While `blocked`, newer content sits in the composer and sending waits for the operator to choose. */
type Unsent = Staged & { uploading?: boolean; failed?: Staged; blocked?: boolean; pending?: Staged; page?: string };
// A pending message from a previous page may have been accepted. Never replay it.
const page = crypto.randomUUID();
const listeners = new Set<() => void>();
const subscribe = (notify: () => void) => {
  listeners.add(notify);
  return () => {
    listeners.delete(notify);
  };
};

function attachment(value: unknown): value is Attachment {
  return (
    !!value &&
    typeof value === "object" &&
    "name" in value &&
    typeof value.name === "string" &&
    "id" in value &&
    typeof value.id === "string" &&
    (!("path" in value) || typeof value.path === "string")
  );
}

function staged(value: unknown): Staged | undefined {
  if (
    !value ||
    typeof value !== "object" ||
    !("text" in value) ||
    typeof value.text !== "string" ||
    !("files" in value) ||
    !Array.isArray(value.files)
  )
    return undefined;
  const excluded =
    "excluded" in value && Array.isArray(value.excluded)
      ? value.excluded.filter((path): path is string => typeof path === "string")
      : [];
  const pictures =
    "pictures" in value && Array.isArray(value.pictures)
      ? value.pictures.filter(pictureRef)
      : undefined;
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
        const blocked = "blocked" in value && value.blocked === true;
        if (pending && (!("page" in value) || value.page !== page)) {
          return { ...refused({ ...now, failed, pending }), blocked: true, page };
        }
        const uploading = "uploading" in value && value.uploading === true && "page" in value && value.page === page;
        return { ...now, failed, blocked, pending, uploading, page };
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
  const pending = { ...take(now), pictures };
  return { text: "", files: [], excluded: [], failed: now.failed, pending, page };
}

const take = (now: Staged): Staged => ({
  text: now.text,
  files: now.files,
  excluded: now.excluded,
  pictures: now.pictures,
});

/** A refused send returns to the composer if it is still empty. Otherwise it is parked and sending pauses until the operator chooses. */
export function refused(now: Unsent): Unsent {
  const { pending, ...current } = now;
  if (!pending) return now;
  // With an existing recovery slot the composer is locked until this request settles.
  if (current.failed || (idle(current) && !current.uploading)) return { ...pending, failed: current.failed, page };
  return { ...current, failed: pending, blocked: true };
}

/** Exchange the composer and the parked message. Neither is altered or combined, so the chosen one can be sent while the other stays recoverable. */
export function swapped(now: Unsent): Unsent {
  const { failed, pending } = now;
  if (!failed) return now;
  return { ...failed, failed: idle(now) ? undefined : take(now), pending, page };
}

/** An upload or send can settle after a switch. Update its original slot and notify any reopened composer. */
export function useUnsent(project: string, branch: string, slot: "unsent" | "first" = "unsent") {
  const key = slot + ":" + JSON.stringify([project, branch]);
  const snapshot = () => sessionStorage.getItem(key);
  const value = read(useSyncExternalStore(subscribe, snapshot));
  /** Apply an edit to the slot read now and return what it replaced. */
  const change = (edit: (now: Unsent) => Unsent): Unsent => {
    const before = read(snapshot());
    const next = edit(before);
    if (idle(next) && !next.failed && !next.pending && !next.uploading) sessionStorage.removeItem(key);
    else sessionStorage.setItem(key, JSON.stringify({ ...next, page }));
    listeners.forEach((notify) => notify());
    return before;
  };
  return { ...value, change };
}
