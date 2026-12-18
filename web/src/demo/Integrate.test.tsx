import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  BOTH,
  acceptActions,
  GLASS,
  type User,
  adapted,
  approveWork,
  arrive,
  branchFrom,
  card,
  compared,
  enabled,
  finish,
  guardNetwork,
  latestRevision,
  launch,
  only,
  openDisclosures,
  openMainPlace,
  openingOf,
  pictureAt,
  reachMain3,
  refresh,
  results,
  run,
  selected,
  shown,
  subject,
} from "./operator";

/*
 * Bringing one finding back to a changed Main in the demo (#333 R3, R4), as an operator sees it, from an exploration that has
 * finished (#333 R1, R2; see `Explore.test.tsx` for its vocabulary, which this file also uses). Main is at revision 3: tinted, with
 * Composition and Palette and no Texture. New for this slice, and the only names it asks the implementation to meet:
 *   - the selected exploration card's region offers a button whose name contains "adapt". It opens Integration, which the sidebar
 *     lists as its own link to an `/integrations/...` address, marked as the current page while open. The conversation's subject
 *     there differs from Main's and from the fork's. Opening it runs nothing;
 *   - Integration has a region whose name starts with "source" (the earlier iteration's picture, its "Iteration" inputs by role and
 *     one checkbox for each effect its evidence shows, named for the effect), a region whose name contains "current main" (Main's
 *     latest picture, its inputs by role as list items, and a link to that revision) and a region whose name contains
 *     "adaptation" with the words "budget", a button whose name contains "approve", enabled while an effect is chosen, and a
 *     button whose name contains "decline";
 *   - once approved, the same "progress" region and "stop" control as an exploration, and a region named "Candidates" whose cards
 *     are toggle buttons like the exploration's, each arriving with one call of the clock. The selected candidate sits in the
 *     "selected result" region, whose comparison ("compar") holds Main's picture and the candidate's, and which offers a button
 *     whose name contains "accept" only while the candidate was adapted to the Main that is current;
 *   - once Main has moved on, a button whose name contains "review again" (or "fresh review") brings Integration's current Main up to
 *     date without starting work.
 * Where the pictures look different and how the layout reads is for the browser scenario; no sentence of copy or structure is fixed.
 */

guardNetwork();

const integrationLink = () =>
  within(screen.getByRole("navigation", { name: "Project sidebar" }))
    .getAllByRole("link")
    .find((link) => (link.getAttribute("href") ?? "").startsWith("/integrations/")) as HTMLElement;

/** Main 3, with the exploration from Main 2 finished. */
async function reachExploration(user: User) {
  const reached = await reachMain3(user);
  const mainPicture = await pictureAt(user, reached.removedHref);
  await branchFrom(user, reached.tintedHref);
  await approveWork(user);
  await finish();
  return { ...reached, mainPicture };
}

/** Selects the exploration card named `finding` and opens Integration for it. */
async function adaptFrom(user: User, finding: RegExp) {
  await user.click(card(/exploration results/i, finding));
  const sourcePicture = selected().getByRole("img", { name: "Output 1" }).getAttribute("src");
  const sourceHref = openingOf();
  await user.click(selected().getByRole("button", { name: /adapt/i }));
  await screen.findByRole("region", { name: /adaptation/i });
  return { sourcePicture, sourceHref };
}

/** Approved adaptation of the glass finding, with every candidate arrived. */
async function reachCandidates(user: User) {
  const reached = await reachExploration(user);
  const source = await adaptFrom(user, GLASS);
  await approveWork(user);
  await finish();
  expect(adapted().length).toBeGreaterThanOrEqual(3);
  return { ...reached, ...source };
}

test("choosing a finding opens Integration beside current Main without running anything, glass alone chosen though the evidence shows rain; approval starts candidates on two inputs with the tint, and declining keeps everything", async () => {
  const user = userEvent.setup();
  const view = launch();
  const { mainPicture } = await reachExploration(user);
  const forkSubject = subject();
  const { sourcePicture } = await adaptFrom(user, BOTH);

  const source = within(screen.getByRole("region", { name: /^source/i }));
  const current = within(screen.getByRole("region", { name: /current main/i }));
  expect(source.getAllByRole("img").map((image) => image.getAttribute("src"))).toContain(sourcePicture);
  expect(current.getAllByRole("img").map((image) => image.getAttribute("src"))).toContain(mainPicture);
  expect(sourcePicture).not.toBe(mainPicture);
  expect(source.getByRole("listitem", { name: "Texture" })).toBeDefined();
  expect(current.queryByRole("listitem", { name: "Texture" })).toBeNull();
  for (const role of ["Composition", "Palette"]) expect(current.getByRole("listitem", { name: role })).toBeDefined();
  expect(current.getAllByRole("link").some((link) => link.getAttribute("href") === "/main/revisions/3")).toBe(true);

  const glass = source.getByRole("checkbox", { name: /glass/i });
  expect(glass).toBeChecked();
  expect(source.getByRole("checkbox", { name: /rain/i })).not.toBeChecked();
  const adaptation = within(screen.getByRole("region", { name: /adaptation/i }));
  expect(adaptation.getByText(/budget/i)).toBeDefined();
  await user.click(glass);
  expect(adaptation.getByRole("button", { name: /approve/i })).toBeDisabled();
  await user.click(glass);
  expect(adaptation.getByRole("button", { name: /approve/i })).toBeEnabled();

  expect(integrationLink().getAttribute("aria-current")).toBe("page");
  expect(subject()).not.toBe(forkSubject);
  expect(subject()).not.toMatch(/^main$/i);
  expect(adapted()).toEqual([]);
  expect(screen.queryByRole("region", { name: /progress/i })).toBeNull();
  refresh(view);
  await screen.findByRole("region", { name: /adaptation/i });
  expect(within(screen.getByRole("region", { name: /^source/i })).getByRole("checkbox", { name: /glass/i })).toBeChecked();
  expect(adapted()).toEqual([]);

  await approveWork(user);
  expect(adapted()).toEqual([]);
  await arrive();
  expect(adapted()).toHaveLength(1);
  await finish();
  const candidates = adapted();
  expect(candidates.length).toBeGreaterThanOrEqual(3);

  const pictures: string[] = [];
  for (const each of candidates) {
    await user.click(each);
    const picture = selected().getByRole("img", { name: "Output 1" }).getAttribute("src") ?? "";
    pictures.push(picture);
    expect([...compared()].sort()).toEqual([mainPicture, picture].sort());
  }
  expect(new Set(pictures).size).toBe(candidates.length);
  expect(pictures).not.toContain(mainPicture);
  expect(pictures).not.toContain(sourcePicture);

  await user.click(candidates[0] as HTMLElement);
  await user.click(selected().getByRole("link", { name: /open.*result|full result/i }));
  const inspected = within((await screen.findByRole("region", { name: "Result" })) as HTMLElement).getByRole("region", { name: "Iteration" });
  await openDisclosures(user, inspected);
  for (const role of ["Composition", "Palette"]) expect(within(inspected).getByRole("listitem", { name: role })).toBeDefined();
  expect(within(inspected).queryByRole("listitem", { name: "Texture" })).toBeNull();
  expect(within(inspected).getByRole("list", { name: "Settings" }).textContent).toMatch(/tint/i);
  expect(within(inspected).getByRole("list", { name: "Applied" }).textContent).toMatch(/glass/i);
  expect(within(inspected).getByRole("list", { name: "Applied" }).textContent).not.toMatch(/rain/i);

  await user.click(integrationLink());
  await user.click(screen.getByRole("button", { name: /decline/i }));
  await openMainPlace(user);
  expect(latestRevision()).toBe(3);
  expect(results()).toHaveLength(3);
  expect(screen.queryByRole("radiogroup", { name: /texture/i })).toBeNull();
  await user.click(integrationLink());
  await screen.findByRole("region", { name: /^source/i });
  expect(adapted()).toHaveLength(candidates.length);
  await user.click(adapted()[0] as HTMLElement);
  expect(acceptActions()).toEqual([]);
  refresh(view);
  await screen.findByRole("region", { name: /^source/i });
  expect(adapted()).toHaveLength(candidates.length);
  expect(latestRevision()).toBe(3);
});

test("accepting an earlier candidate once makes Main 4 with the tint, glass and two inputs, linked to the candidate and its source, while the exploration still shows Texture", async () => {
  const user = userEvent.setup();
  const view = launch();
  const { sourceHref } = await reachCandidates(user);

  await user.click(adapted()[0] as HTMLElement);
  const picture = selected().getByRole("img", { name: "Output 1" }).getAttribute("src") ?? "";
  const candidateHref = openingOf();
  await user.click(within(screen.getByRole("region", { name: /selected result/i })).getByRole("button", { name: /accept/i }));

  await screen.findByRole("radiogroup", { name: /composition/i });
  await waitFor(() => expect(latestRevision()).toBe(4));
  expect(screen.getByRole("radiogroup", { name: /palette/i })).toBeDefined();
  expect(screen.queryByRole("radiogroup", { name: /texture/i })).toBeNull();
  expect(shown()).toContain(picture);
  expect(enabled(/run again/i)).toHaveLength(1);
  expect(results()).toHaveLength(4);
  expect(results()).toContain(candidateHref);

  await user.click(screen.getAllByRole("link").find((link) => link.getAttribute("href") === "/main/revisions/4") as HTMLElement);
  const revision = within(await screen.findByRole("region", { name: /revision 4/i }));
  expect(revision.getByRole("img", { name: "Output 1" }).getAttribute("src")).toBe(picture);
  expect(revision.getByRole("link", { name: /source result/i }).getAttribute("href")).toBe(candidateHref);
  await user.click(revision.getAllByRole("link").find((link) => link.getAttribute("href") === sourceHref) as HTMLElement);
  const history = (await screen.findByRole("region", { name: "Result" })) as HTMLElement;
  const earlier = within(history).getByRole("region", { name: "Iteration" });
  expect(within(earlier).getByRole("listitem", { name: "Texture" })).toBeDefined();

  await user.click(integrationLink());
  await screen.findByRole("region", { name: /^source/i });
  for (const [position, each] of adapted().entries()) {
    await user.click(each);
    expect(acceptActions(), "a candidate is accepted once").toEqual([]);
    // Whichever candidate is selected, only the accepted one (the first) is marked as Main's revision 4, and it is told apart from the selection.
    adapted().forEach((other, index) => {
      expect(/revision 4/i.test(other.textContent ?? ""), "only the accepted candidate says where it went").toBe(index === 0);
      expect(other.getAttribute("aria-pressed") === "true", "exactly the selected card is pressed").toBe(index === position);
    });
  }
  expect(latestRevision()).toBe(4);

  refresh(view);
  await screen.findByRole("region", { name: /^source/i });
  await openMainPlace(user);
  expect(latestRevision()).toBe(4);
  expect(results()).toHaveLength(4);
  expect(shown()).toContain(picture);
});

test("a candidate adapted to a Main that has since moved is not applied: Main keeps its own result and a fresh review is offered", async () => {
  const user = userEvent.setup();
  launch();
  await reachCandidates(user);
  const before = adapted().length;

  await openMainPlace(user);
  await run(user, only(/run again/i));
  expect(latestRevision()).toBe(4);
  await user.click(integrationLink());
  await user.click(adapted()[0] as HTMLElement);
  expect(acceptActions()).toEqual([]);
  expect(latestRevision()).toBe(4);

  await user.click(screen.getByRole("button", { name: /review again|fresh review/i }));
  const current = within(screen.getByRole("region", { name: /current main/i }));
  expect(current.getAllByRole("link").some((link) => link.getAttribute("href") === "/main/revisions/4")).toBe(true);
  expect(within(screen.getByRole("region", { name: /adaptation/i })).getByRole("button", { name: /approve/i })).toBeEnabled();
  expect(adapted()).toHaveLength(before);
  expect(latestRevision()).toBe(4);
});
