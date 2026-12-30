import { useCallback, useEffect, useRef, useState } from "react";
import type { Draft, FieldError, StudioProps } from "./studio";
import { fieldsOf } from "./studio";
import { fixedRandomness } from "./DraftReview";

/** Quiet time after the last keystroke before a draft is saved. */
export const SAVE_DELAY = 700;

export type SaveState = "saved" | "saving" | "unsaved";
export type Settle = () => Promise<boolean>;

type Options = {
  initial: Draft;
  /** The draft the tab currently holds, adopted when newer than what is shown. */
  incoming: Draft | null;
  tabId: string;
  saveDraft: StudioProps["saveDraft"];
  /** Whether an edit is held back as invalid, which stops the workspace from settling this draft. */
  blocked: boolean;
  register?: (settle: Settle | null) => void;
  /** Called when a different or newer draft replaces what is shown. */
  onAdopt: () => void;
};

/** The saved life of one draft: typing is held, saved one request at a time, and replaced only by newer drafts. */
export function useDraftPersistence({ initial, incoming, tabId, saveDraft, blocked, register, onAdopt }: Options) {
  const [draft, setDraft] = useState(initial);
  const [errors, setErrors] = useState<FieldError[]>([]);
  const [saveState, setSaveState] = useState<SaveState>("saved");
  const draftRef = useRef<Draft>(draft);
  const dirty = useRef(false);
  const saving = useRef(false);
  const closed = useRef(false);
  const chain = useRef<Promise<boolean>>(Promise.resolve(true));
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const save = useRef(saveDraft);
  const adopted = useRef(onAdopt);
  useEffect(() => {
    save.current = saveDraft;
    adopted.current = onAdopt;
  }, [saveDraft, onAdopt]);

  /** Saves until nothing typed is unsaved. Saves run one at a time, each carrying the revision the last one earned. */
  const settle = useCallback((): Promise<boolean> => {
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = null;
    const run = chain.current.then(async () => {
      while (dirty.current && !closed.current) {
        const snapshot = draftRef.current;
        dirty.current = false;
        saving.current = true;
        setSaveState("saving");
        try {
          const ack = await save.current(tabId, snapshot);
          draftRef.current = { ...draftRef.current, draft_id: ack.draft_id, revision: ack.revision };
          setDraft(draftRef.current);
          setErrors([]);
        } catch (error) {
          // Keep the typing: it stays unsaved until a later save or approval succeeds.
          dirty.current = true;
          saving.current = false;
          setErrors(fieldsOf(error));
          setSaveState("unsaved");
          return false;
        }
        saving.current = false;
      }
      setSaveState(dirty.current ? "unsaved" : "saved");
      return !dirty.current;
    });
    chain.current = run;
    return run;
  }, [tabId]);
  const settleRef = useRef(settle);
  useEffect(() => {
    settleRef.current = settle;
  }, [settle]);

  // Adopt a draft changed elsewhere (refresh, review, agent) only when it is newer than what is shown.
  useEffect(() => {
    if (incoming === null) return;
    const local = draftRef.current;
    if (incoming.draft_id === local.draft_id) {
      if (Number(incoming.revision) <= Number(local.revision) || dirty.current || saving.current) return;
    } else {
      // A replacement draft: typing in the old one no longer has anywhere to go.
      if (timer.current !== null) clearTimeout(timer.current);
      timer.current = null;
      dirty.current = false;
    }
    draftRef.current = incoming;
    setDraft(incoming);
    adopted.current();
    setSaveState("saved");
  }, [incoming, saveState]);

  // Let the workspace settle this draft before it navigates away.
  useEffect(() => {
    register?.(() => (blocked ? Promise.resolve(false) : settleRef.current()));
    return () => register?.(null);
  }, [blocked, register]);

  // Settle pending edits when the form goes away.
  useEffect(
    () => () => {
      if (dirty.current && !closed.current) void settleRef.current();
    },
    [],
  );

  const update = (patch: Partial<Draft>) => {
    const next: Draft = { ...draftRef.current, ...patch };
    // Fully fixed randomness is one draw; a locked draft shows and sends that.
    if (next.execution && fixedRandomness(next.controls) && Number(next.execution.count) !== 1)
      next.execution = { ...next.execution, count: 1 };
    draftRef.current = next;
    dirty.current = true;
    setDraft(next);
    setSaveState(saving.current ? "saving" : "unsaved");
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = setTimeout(() => void settle(), SAVE_DELAY);
  };

  /** Stops saving, as cancelling does. Waits for any save in flight; the returned undo resumes saving if cancelling fails. */
  const close = () => {
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = null;
    const unsaved = dirty.current;
    dirty.current = false;
    closed.current = true;
    return {
      idle: () => chain.current,
      reopen: () => {
        closed.current = false;
        dirty.current = unsaved || dirty.current;
      },
    };
  };

  return { draft, draftRef, errors, setErrors, saveState, settle, update, close };
}
