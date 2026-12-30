import type { Act } from "./studio";

/** Compile-time regression: `npm run typecheck` fails when a directive below becomes unused. */
export const checkActionArguments = (act: Act, unknownAction: "stop" | "send") => {
  // @ts-expect-error Send names its basis explicitly, even when the basis is null.
  void act("send", { tab: "t", text: "hi" });
  // @ts-expect-error Required fields cannot be left out by dropping the arguments.
  void act("stop");
  // @ts-expect-error Required fields cannot be left out by passing an empty object.
  void act("stop", {});
  void act("send", { tab: "t", text: "hi", basis: null });
  // @ts-expect-error A union of actions cannot omit fields required by either one.
  void act(unknownAction, {});
  void act("close_project");
};
