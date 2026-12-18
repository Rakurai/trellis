import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { DemoApp } from "./DemoApp";
import { approveWork, branchFrom, explored, guardNetwork, reachMain3 } from "./operator";

/*
 * What the demo asks of its clock (#333): nothing before the operator approves, one arrival for each call while the work runs, and
 * nothing once it has stopped, finished or the demo has closed. A reload resumes running work at one arrival for each call.
 */

guardNetwork();

function counting() {
  const callbacks = new Set<() => void>();
  return {
    callbacks,
    clock: {
      every: (callback: () => void) => {
        callbacks.add(callback);
        return () => void callbacks.delete(callback);
      },
    },
    call: () => act(async () => void [...callbacks].forEach((callback) => callback())),
  };
}

const open = (clock: ReturnType<typeof counting>["clock"]) => render(<DemoApp storage={window.sessionStorage} clock={clock} />);
const stopButton = () => within(screen.getByRole("main")).queryByRole("button", { name: /stop/i });

test("the clock is followed only while exploration runs, resumes after a reload at one arrival a call, and is let go on stop and on closing", async () => {
  const user = userEvent.setup();
  const ticks = counting();
  const view = open(ticks.clock);
  const { tintedHref } = await reachMain3(user);
  await branchFrom(user, tintedHref);
  expect(ticks.callbacks.size).toBe(0);

  await approveWork(user);
  expect(ticks.callbacks.size).toBe(1);
  await ticks.call();
  expect(explored()).toHaveLength(1);

  view.unmount();
  expect(ticks.callbacks.size).toBe(0);
  window.history.replaceState(null, "", window.location.pathname);
  const again = open(ticks.clock);
  await screen.findByRole("region", { name: /exploration results/i });
  expect(ticks.callbacks.size).toBe(1);
  await ticks.call();
  expect(explored()).toHaveLength(2);

  await user.click(stopButton() as HTMLElement);
  expect(ticks.callbacks.size).toBe(0);
  await ticks.call();
  expect(explored()).toHaveLength(2);
  again.unmount();
  window.history.replaceState(null, "", window.location.pathname);
  open(ticks.clock);
  await screen.findByRole("region", { name: /exploration results/i });
  expect(ticks.callbacks.size).toBe(0);
});
