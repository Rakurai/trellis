import { createContext, useContext, useLayoutEffect, useMemo, type Dispatch, type SetStateAction } from "react";

/** An assignment holds approval until it settles or its destination goes away. */
export const AssignmentCount = createContext<Dispatch<SetStateAction<number>>>(() => {});

export function useTransfers(project?: string, adoption?: number) {
  const count = useContext(AssignmentCount);
  const transfers = useMemo(() => {
    const pending = new Map<() => boolean, string>();
    function cancel(target?: string) {
      for (const [finish, key] of pending) if (target === undefined || key === target) finish();
    }
    function begin(target: string) {
      // Only the first completion can apply a result. Cancellation also releases approval immediately.
      const finish = () => {
        if (!pending.delete(finish)) return false;
        count(n => n - 1);
        return true;
      };
      pending.set(finish, target);
      count(n => n + 1);
      return finish;
    }
    function replace() {
      cancel();
      return begin("");
    }
    return { begin, replace, cancel };
  }, [count]);
  useLayoutEffect(() => () => transfers.cancel(), [transfers, project, adoption]);
  return transfers;
}
