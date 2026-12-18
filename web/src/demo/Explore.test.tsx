import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { EXAMPLE_DESCRIPTION } from "./draft";
import {
  GLASS,
  RAIN,
  approveWork,
  arrive,
  arriveUntil,
  branchFrom,
  card,
  compared,
  conversation,
  explored,
  finish,
  guardNetwork,
  latestRevision,
  launch,
  openMainPlace,
  openingOf,
  openResult,
  pictureAt,
  reachMain3,
  recorded,
  refresh,
  results,
  say,
  selected,
  shown,
  subject,
  unsent,
} from "./operator";

/*
 * Branching from an earlier Main revision and exploring from it in the demo (#333 R1, R2), as an operator sees it, once Main 1 is
 * accepted, a red tint made Main 2 and removing Texture made Main 3 (`reachMain3`). Setup and vocabulary are those of
 * `EstablishedMain.test.tsx` and `operator.tsx`. Approved wording the app already uses: "Branch from here" on a result's page, the
 * "Forks" list of the sidebar, the "Fork divider" group of a fork's conversation, "Rename fork", the "Conversation" aside with its
 * "Message" box, "Next version" for Main's working place, and the "Iteration" card with its "Settings" and "Applied" lists. New for
 * this slice, and the only names it asks the implementation to meet:
 *   - a fork's workspace shows the starting picture and, as the origin's own "Iteration" card, the starting inputs and settings;
 *     its origin is a link to that result's address with the origin named in words (no internal identifier);
 *   - a region whose name contains "brief" holds a textbox named for the goal (or effect) that starts with a glass distortion, the
 *     words "baseline" and "budget", and a button whose name contains "approve", enabled before anything runs;
 *   - once approved, a region whose name contains "progress" and, while work remains, a button in the workspace whose name
 *     contains "stop"; each call the demo's clock makes brings one simulated iteration, in runs of several;
 *   - a region named "Exploration results" lists each arrived iteration as a toggle button (aria-pressed says which is selected)
 *     whose name carries its effect in plain words: "glass" for a glass distortion, "rain" for rain streaks and both for the
 *     two together; the first card whose name has glass alone arrives before the one that has rain and glass together;
 *   - pressing a card selects it: a region whose name contains "selected result" holds that iteration's picture (shown once, as
 *     "Output 1"), its "Iteration" card and a link whose name contains "open" and "result"; a region whose name contains "compar"
 *     holds two pictures, the starting one and the selected one, and a native select named "compare with" changes the second to
 *     the starting picture or another card without selecting it;
 *   - demo only: `DemoApp` takes a `clock` whose `every(callback)` calls back for each arrival and returns its cancel; closing the
 *     demo cancels it.
 * Where the pictures look different and how the layout reads is for the browser scenario; no sentence of copy or structure is fixed.
 */

guardNetwork();

const nav = () => screen.getByRole("navigation", { name: "Project sidebar" });
const forks = () => within(nav()).queryAllByRole("link").filter((link) => (link.getAttribute("href") ?? "").startsWith("/forks/"));

test("branching from Main 2 after Texture was removed opens an idle fork at that origin, with its inputs, conversation prefix and divider, and nothing runs", async () => {
  const user = userEvent.setup();
  const view = launch();
  const { tintedHref } = await reachMain3(user);
  const start = await pictureAt(user, tintedHref);
  const origin = await recorded(user, await openResult(user, tintedHref), "Texture");
  expect(origin.filename).toBeTruthy();
  await user.click(screen.getByRole("link", { name: /back to main/i }));

  const brief = await branchFrom(user, tintedHref);
  const workspace = within(screen.getByRole("main"));
  const originLink = workspace.getAllByRole("link").find((link) => link.getAttribute("href") === tintedHref);
  expect(originLink, "a link to the origin result").toBeDefined();
  expect(originLink?.textContent).not.toMatch(/demo-/);
  expect(originLink?.textContent).toMatch(/revision 2/i);
  expect(workspace.getAllByRole("img").map((image) => image.getAttribute("src"))).toContain(start);
  expect(await recorded(user, workspace, "Texture")).toEqual(origin);

  expect((brief.getByRole("textbox", { name: /goal|effect/i }) as HTMLInputElement).value).toMatch(/glass/i);
  expect(brief.getByText(/baseline/i)).toBeDefined();
  expect(brief.getByText(/budget/i)).toBeDefined();
  expect(brief.getByRole("button", { name: /approve/i })).toBeEnabled();
  expect(explored()).toEqual([]);
  expect(within(screen.getByRole("main")).queryByRole("button", { name: /stop/i })).toBeNull();

  const talk = conversation();
  expect(talk.textContent).toContain(EXAMPLE_DESCRIPTION);
  expect(talk.textContent).not.toContain("Remove the Texture.");
  const divider = within(talk).getByRole("group", { name: "Fork divider" });
  const dividerLink = within(divider).getByRole("link");
  expect(dividerLink.getAttribute("href")).toBe(tintedHref);
  expect(dividerLink.textContent).not.toMatch(/demo-/);
  expect(forks()).toHaveLength(1);
  expect(forks()[0]?.textContent).toMatch(/revision 2/i);
  expect(forks()[0]?.textContent).not.toMatch(/demo-/);

  await openMainPlace(user);
  expect(results()).toHaveLength(3);
  expect(latestRevision()).toBe(3);

  await user.click(forks()[0] as HTMLElement);
  refresh(view);
  await screen.findByRole("region", { name: /brief/i });
  expect(forks()).toHaveLength(1);
  expect(within(conversation()).getByRole("group", { name: "Fork divider" })).toBeDefined();
  expect(explored()).toEqual([]);
});

test("approved exploration arrives in runs while the selected result, its comparison and the discussion stay put; every iteration is kept and distinct", async () => {
  const user = userEvent.setup();
  const view = launch();
  const { tintedHref } = await reachMain3(user);
  const start = await pictureAt(user, tintedHref);
  await branchFrom(user, tintedHref);
  await approveWork(user);
  expect(explored()).toEqual([]);

  await arriveUntil(() => explored().some((each) => GLASS.test(each.getAttribute("aria-label") ?? each.textContent ?? "")));
  const glass = card(/exploration results/i, GLASS);
  await user.click(glass);
  expect(glass).toHaveAttribute("aria-pressed", "true");
  const glassPicture = within(screen.getByRole("region", { name: /selected result/i })).getByRole("img", { name: "Output 1" }).getAttribute("src");
  expect(glassPicture).toMatch(/^data:/);
  expect(glassPicture).not.toBe(start);
  expect([...compared()].sort()).toEqual([start, glassPicture].sort());

  await say(user, "How strong is the glass?");
  const topic = subject();
  const arrived = explored().length;
  await arrive(2);
  expect(explored()).toHaveLength(arrived + 2);
  expect(within(screen.getByRole("main")).queryByRole("button", { name: /stop/i })).not.toBeNull();
  expect(card(/exploration results/i, GLASS)).toHaveAttribute("aria-pressed", "true");
  expect(selected().getByRole("img", { name: "Output 1" }).getAttribute("src")).toBe(glassPicture);
  expect([...compared()].sort()).toEqual([start, glassPicture].sort());
  expect(conversation().textContent).toContain("How strong is the glass?");
  expect(conversation().textContent).toContain(EXAMPLE_DESCRIPTION);
  expect(subject()).toBe(topic);

  await arriveUntil(() => explored().some((each) => RAIN.test(each.getAttribute("aria-label") ?? each.textContent ?? "")));
  const rain = card(/exploration results/i, RAIN);
  const compareWith = screen.getByRole("combobox", { name: /compare with/i });
  await user.selectOptions(compareWith, within(compareWith).getAllByRole("option", { name: RAIN })[0] as HTMLElement);
  expect(compared()).toHaveLength(2);
  expect(compared()).toContain(glassPicture);
  expect(rain).toHaveAttribute("aria-pressed", "false");
  expect(card(/exploration results/i, GLASS)).toHaveAttribute("aria-pressed", "true");

  await finish();
  const everything = explored();
  expect(everything.length).toBeGreaterThanOrEqual(4);
  expect(within(screen.getByRole("region", { name: /exploration results/i })).getAllByRole("group", { name: /^run \d/i }).length).toBeGreaterThanOrEqual(2);
  const pictures: string[] = [];
  for (const each of everything) {
    await user.click(each);
    pictures.push(selected().getByRole("img", { name: "Output 1" }).getAttribute("src") ?? "");
  }
  expect(new Set(pictures).size).toBe(everything.length);
  expect(pictures).not.toContain(start);

  await user.click(card(/exploration results/i, GLASS));
  refresh(view);
  await screen.findByRole("region", { name: /exploration results/i });
  expect(explored()).toHaveLength(everything.length);
  expect(card(/exploration results/i, GLASS)).toHaveAttribute("aria-pressed", "true");
  expect(shown()).toContain(glassPicture);
  expect(within(screen.getByRole("main")).queryByRole("button", { name: /stop/i })).toBeNull();

  await openMainPlace(user);
  expect(results()).toHaveLength(3);
  expect(latestRevision()).toBe(3);
});

test("stopping keeps what arrived and brings nothing more; each thread keeps its selection and unsent message across switches; another idle fork starts from a kept iteration", async () => {
  const user = userEvent.setup();
  const view = launch();
  const { tintedHref } = await reachMain3(user);
  await branchFrom(user, tintedHref);
  await approveWork(user);
  await arriveUntil(() => explored().length > 0);
  await user.click(card(/exploration results/i, GLASS));
  const glassPicture = selected().getByRole("img", { name: "Output 1" }).getAttribute("src");
  const glassHref = openingOf();

  await user.click(within(screen.getByRole("main")).getByRole("button", { name: /stop/i }));
  const kept = explored().length;
  await arrive(4);
  expect(explored()).toHaveLength(kept);
  expect(within(screen.getByRole("main")).queryByRole("button", { name: /stop/i })).toBeNull();
  refresh(view);
  await screen.findByRole("region", { name: /exploration results/i });
  await arrive(2);
  expect(explored()).toHaveLength(kept);
  expect(card(/exploration results/i, GLASS)).toHaveAttribute("aria-pressed", "true");

  const forkSubject = subject();
  await user.type(within(conversation()).getByRole("textbox", { name: "Message" }), "Ask about the glass later");
  await openMainPlace(user);
  const mainSubject = subject();
  expect(mainSubject).not.toBe(forkSubject);
  expect(unsent()).toBe("");
  await user.type(within(conversation()).getByRole("textbox", { name: "Message" }), "Main draft");
  await user.click(forks()[0] as HTMLElement);
  await screen.findByRole("region", { name: /exploration results/i });
  expect(subject()).toBe(forkSubject);
  expect(unsent()).toBe("Ask about the glass later");
  expect(card(/exploration results/i, GLASS)).toHaveAttribute("aria-pressed", "true");
  expect(selected().getByRole("img", { name: "Output 1" }).getAttribute("src")).toBe(glassPicture);
  await openMainPlace(user);
  expect(subject()).toBe(mainSubject);
  expect(unsent()).toBe("Main draft");

  await user.click(forks()[0] as HTMLElement);
  await user.click(selected().getByRole("link", { name: /open.*result|full result/i }));
  const result = within(await screen.findByRole("region", { name: "Result" }));
  await user.click(result.getByRole("button", { name: "Branch from here" }));
  const brief = within(await screen.findByRole("region", { name: /brief/i }));
  expect(brief.getByRole("button", { name: /approve/i })).toBeEnabled();
  expect(explored()).toEqual([]);
  expect(forks()).toHaveLength(2);
  const originLink = within(screen.getByRole("main")).getAllByRole("link").find((link) => link.getAttribute("href") === glassHref);
  expect(originLink, "a link to the iteration it began from").toBeDefined();
  expect(originLink?.textContent).not.toMatch(/demo-/);

  await user.click(forks()[0] as HTMLElement);
  await screen.findByRole("region", { name: /exploration results/i });
  expect(explored()).toHaveLength(kept);
  await openMainPlace(user);
  expect(results()).toHaveLength(3);
  expect(latestRevision()).toBe(3);
});
