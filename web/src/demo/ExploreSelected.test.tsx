import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { GLASS, approveWork, arrive, branchFrom, card, conversation, explored, guardNetwork, launch, reachMain3, say } from "./operator";

/*
 * What the fork says for itself (#335): its default title is its own, set apart from the historical result it began from, and the
 * scripted answer after a selection speaks of the selected record, even when it is not the latest, and invents no figure.
 */

guardNetwork();

const nav = () => screen.getByRole("navigation", { name: "Project sidebar" });
const forkLinks = () => within(nav()).queryAllByRole("link").filter((link) => (link.getAttribute("href") ?? "").startsWith("/forks/"));

test("a new fork is titled apart from its origin, and an answer after selecting an earlier iteration reports that iteration's change and score", async () => {
  const user = userEvent.setup();
  launch();
  const { tintedHref } = await reachMain3(user);
  await branchFrom(user, tintedHref);
  const title = forkLinks()[0]?.textContent ?? "";
  expect(title).toMatch(/^Fork of /);

  await approveWork(user);
  await arrive(2);
  expect(explored()).toHaveLength(2);
  await user.click(card(/exploration results/i, GLASS));

  await say(user, "How strong is the glass?");
  const said = conversation().textContent ?? "";
  expect(said).toMatch(/reeded glass/i);
  expect(said).toContain("0.41");
  expect(said).not.toContain("0.77");
  expect(said).not.toMatch(/heavy rain/i);
});
