import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { enabled, guardNetwork, latestRevision, launch, openResult, results } from "./operator";

/*
 * The seeded example (Rain study, Main revision 1) gets the same established workspace as a project the operator accepted Main 1 in:
 * its picture large, Run again, a red tint to try and the same results, with no re-entry. Vocabulary is that of
 * `EstablishedMain.test.tsx`.
 */

guardNetwork();

test("the example opens its working place on its own Main picture, and runs again and takes a red tint like any established Main", async () => {
  const user = userEvent.setup();
  launch();
  await user.click(await within(await screen.findByRole("list", { name: "Projects" })).findByRole("button", { name: "Rain study" }));
  await user.click(await within(await screen.findByRole("navigation", { name: "Project sidebar" })).findByRole("link", { name: "Next version" }));

  const lake = await screen.findByRole("img", { name: "Main revision 1" });
  expect(lake.getAttribute("src")).toMatch(/^data:image\/svg\+xml/);
  expect(results()).toHaveLength(1);
  expect(latestRevision()).toBe(1);

  await user.click(screen.getByRole("button", { name: /run again/i }));
  await waitFor(() => expect(results()).toHaveLength(2));
  expect(latestRevision()).toBe(2);

  await user.click(screen.getByRole("button", { name: /red tint/i }));
  await user.click(enabled(/apply and run/i)[0] as HTMLElement);
  await waitFor(() => expect(results()).toHaveLength(3));
  expect(latestRevision()).toBe(3);
  const compared = within(screen.getByRole("region", { name: /compar/i })).getAllByRole("img");
  expect(compared).toHaveLength(2);
  expect(compared[1]?.getAttribute("src")).not.toBe(compared[0]?.getAttribute("src"));

  // The example's own first result stays Main 1's source, and a measurement of it keeps to its card.
  const [first] = results();
  const result = await openResult(user, first as string);
  await user.click(enabled(/measure/i)[0] as HTMLElement);
  const card = await result.findByRole("region", { name: "Iteration" });
  await waitFor(() => expect(within(within(card).getByRole("region", { name: "Assessment" })).getAllByRole("listitem")).toHaveLength(1));
});
