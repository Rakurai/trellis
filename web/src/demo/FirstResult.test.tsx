import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  ROLES,
  approvals,
  approve,
  backToMain,
  chooseImage,
  chooseSampler,
  fixSeed,
  guardNetwork,
  launch,
  openResult,
  outputPicture,
  prepare,
  recorded,
  refresh,
  results,
  revisions,
  sendExample,
  setNumber,
  startProject,
} from "./operator";

/*
 * Approving a first render and choosing an earlier result as Main 1 in the demo (#327), as an operator sees it: `DemoApp` over the
 * tab's storage, a refresh being a second render over the same storage, and a global `fetch` that fails the test if anything
 * reaches it (see `operator.tsx`). The operator's journey, not the demo's internals, is what these fix.
 *
 * Vocabulary shared with `PrepareWorkflow.test.tsx` (radio groups per role, numeric grain and seed, the "Expected output" picture,
 * the example button) and with the app's own result surfaces ("Result", "Iteration", "Acceptance" regions, "Back to Main", the
 * `/results/<id>` and `/main/revisions/<n>` addresses). New for this slice, and the only names it asks the implementation to meet:
 *   - on the prepared draft, a button whose name contains "approve" that is offered only once every image is chosen and settings
 *     are valid; pressing it runs one simulated execution and leaves the operator on that result's page;
 *   - a native select named by "sampler" among the draft's settings;
 *   - Main's working place lists every result of the project in its "Results" region as a link to its `/results/<id>` address;
 *   - on a result's page, a button whose name contains "accept" offers it as Main, until Main has a revision.
 * No sentence of copy, order of paragraphs or component structure is fixed.
 */

guardNetwork();

test("the expected output follows each input: composition, palette, texture and grain each change it, and the same choices bring it back", async () => {
  const user = userEvent.setup();
  launch();
  await startProject(user, "Harbor lights");
  await sendExample(user);
  await prepare(user, [0, 0, 0], "0");

  const preview = async () => ((await screen.findByRole("img", { name: /expected output/i })) as HTMLImageElement).getAttribute("src") ?? "";
  const base = await preview();
  expect(base).toMatch(/^data:/);

  for (const role of ROLES) {
    await chooseImage(user, role, 1);
    expect(await preview(), `${role} changes the picture`).not.toBe(base);
    await chooseImage(user, role, 0);
    expect(await preview(), `${role} restored`).toBe(base);
  }
  await setNumber(user, /grain/i, "0.9");
  const heavy = await preview();
  expect(heavy).not.toBe(base);
  await setNumber(user, /grain/i, "0.1");
  expect(await preview()).not.toBe(heavy);
});

test("approving offers one execution once every image is chosen, shows its result once and leaves Main empty; repeating or refreshing adds nothing; a changed draft needs a fresh approval", async () => {
  const user = userEvent.setup();
  const view = launch();
  await startProject(user, "Harbor lights");
  await sendExample(user);
  expect(approvals()).toEqual([]);
  await chooseImage(user, "Composition", 0);
  await chooseImage(user, "Palette", 0);
  expect(approvals()).toEqual([]);
  await chooseImage(user, "Texture", 0);
  await fixSeed(user, "0");
  expect(approvals()).toHaveLength(1);
  expect(results()).toEqual([]);

  const first = await approve(user);
  const card = within(await first.findByRole("region", { name: "Iteration" }));
  expect(card.getByRole("region", { name: "Execution" })).toHaveTextContent(/succeeded/i);
  const picture = outputPicture(first);
  // The seed the operator typed is recorded as typed: zero is neither dropped nor read as a random draw.
  expect(card.getByRole("list", { name: "Settings" }).textContent).toMatch(/seed\W*0\b/i);
  expect(results()).toHaveLength(1);
  expect(revisions()).toEqual([]);
  const [href] = results();

  await backToMain(user);
  expect(results()).toEqual([href]);
  expect(revisions()).toEqual([]);
  // The draft is unchanged, so a repeated request is not a new execution.
  for (const repeat of approvals()) await user.click(repeat);
  expect(results()).toEqual([href]);

  refresh(view);
  await screen.findByRole("radiogroup", { name: /composition/i });
  expect(results()).toEqual([href]);
  expect(revisions()).toEqual([]);

  // Changing the draft is a different candidate: the earlier approval does not carry over.
  await setNumber(user, /grain/i, "0.6");
  const second = await approve(user);
  expect(results()).toHaveLength(2);
  expect(results()).toContain(href);
  expect(outputPicture(second)).not.toBe(picture);
  expect(revisions()).toEqual([]);
});

test("a second proposal differs in sampler, seed and reference bytes under one filename, and accepting the earlier result makes it Main 1 with both results kept", async () => {
  const user = userEvent.setup();
  const view = launch();
  await startProject(user, "Harbor lights");
  await sendExample(user);
  await prepare(user, [0, 0, 0], "0");
  const firstResult = await approve(user);
  const firstPicture = outputPicture(firstResult);
  const firstFacts = await recorded(user, firstResult);
  const [firstHref] = results();
  await backToMain(user);

  await chooseSampler(user);
  await chooseImage(user, "Composition", 1);
  await fixSeed(user, "7");
  const secondResult = await approve(user);
  const secondPicture = outputPicture(secondResult);
  const secondFacts = await recorded(user, secondResult);
  const secondHref = results().find((href) => href !== firstHref);
  expect(secondHref).toBeDefined();
  expect(secondPicture).not.toBe(firstPicture);

  // One filename, two different sets of bytes; the sampler and seed differ as the operator set them.
  expect(secondFacts.filename).toBe(firstFacts.filename);
  expect(firstFacts.identity).toHaveLength(1);
  expect(secondFacts.identity).toHaveLength(1);
  expect(secondFacts.identity).not.toEqual(firstFacts.identity);
  expect(secondFacts.settings).not.toBe(firstFacts.settings);
  expect(secondFacts.settings).toMatch(/seed\W*7\b/i);
  expect(revisions()).toEqual([]);

  // The operator chooses the earlier one, explicitly.
  await backToMain(user);
  const earlier = await openResult(user, firstHref as string);
  expect(outputPicture(earlier)).toBe(firstPicture);
  const [accept] = earlier.getAllByRole("button", { name: /accept/i });
  await user.click(accept as HTMLElement);
  await waitFor(() => expect(revisions()).toEqual(["/main/revisions/1"]));

  // Main 1 is the earlier result: its picture and its source are that attempt's, not the latest one's.
  await user.click(screen.getAllByRole("link").find((link) => link.getAttribute("href") === "/main/revisions/1") as HTMLElement);
  const main = within(await screen.findByRole("region", { name: /revision 1/i }));
  expect(main.getByRole("img", { name: "Output 1" }).getAttribute("src")).toBe(firstPicture);
  const source = main.getByRole("link", { name: /source result/i });
  expect(source.getAttribute("href")).toBe(firstHref);

  // Repeating the choice, from either result, and refreshing leave one revision and both results inspectable.
  refresh(view);
  await screen.findByRole("region", { name: /revision 1/i });
  await user.click(screen.getByRole("link", { name: /back to main/i }));
  await screen.findByRole("radiogroup", { name: /composition/i });
  expect(revisions()).toEqual(["/main/revisions/1"]);
  expect(results().sort()).toEqual([firstHref, secondHref].sort());
  for (const href of [secondHref as string, firstHref as string]) {
    const result = await openResult(user, href);
    for (const repeat of result.queryAllByRole("button", { name: /accept/i })) await user.click(repeat);
    expect(outputPicture(result)).toBe(href === firstHref ? firstPicture : secondPicture);
    expect(revisions()).toEqual(["/main/revisions/1"]);
    await backToMain(user);
  }
});

test("starting another project leaves earlier results with their project, and Reset demo discards them", async () => {
  const user = userEvent.setup();
  launch();
  await startProject(user, "Harbor lights");
  await sendExample(user);
  await prepare(user, [1, 1, 1], "3");
  await approve(user);
  await backToMain(user);
  const kept = results();
  expect(kept).toHaveLength(1);

  await user.click(within(await screen.findByRole("navigation", { name: "Project sidebar" })).getByRole("button", { name: "All projects" }));
  await startProject(user, "Fog studies");
  expect(results()).toEqual([]);
  expect(revisions()).toEqual([]);

  await user.click(within(await screen.findByRole("navigation", { name: "Project sidebar" })).getByRole("button", { name: "All projects" }));
  await user.click(within(await screen.findByRole("list", { name: "Projects" })).getByRole("button", { name: "Harbor lights" }));
  await screen.findByRole("radiogroup", { name: /composition/i });
  expect(results()).toEqual(kept);

  await user.click(within(screen.getByRole("region", { name: "Demo session" })).getByRole("button", { name: "Reset demo" }));
  await screen.findByRole("list", { name: "Projects" });
  expect(screen.queryByRole("button", { name: "Harbor lights" })).toBeNull();
});

test("the result chosen as Main says it was accepted as Main revision 1 and links it, the other result is retained with no refusal, and a refresh keeps both", async () => {
  const user = userEvent.setup();
  const view = launch();
  await startProject(user, "Harbor lights");
  await sendExample(user);
  await prepare(user, [0, 0, 0], "0");
  await approve(user);
  const [firstHref] = results();
  await backToMain(user);
  await chooseImage(user, "Composition", 1);
  await fixSeed(user, "7");
  await approve(user);
  const secondHref = results().find((href) => href !== firstHref) as string;
  await backToMain(user);

  const chosen = await openResult(user, firstHref as string);
  await user.click(chosen.getAllByRole("button", { name: /accept/i })[0] as HTMLElement);

  const standing = async (href: string) => {
    const region = within((await screen.findByRole("region", { name: "Result" })).querySelector("section[aria-label=Acceptance]") as HTMLElement);
    await waitFor(() => expect(region.getByRole("link", { name: "Main revision 1" }).getAttribute("href")).toBe("/main/revisions/1"));
    const text = region.getByRole("heading", { name: "Acceptance" }).parentElement?.textContent ?? "";
    expect(text, href).not.toMatch(/cannot be accepted|already has revision/i);
    expect(region.queryByRole("button", { name: /accept/i }), href).toBeNull();
    return text;
  };

  // Straight after accepting, and again after a refresh, the chosen result is the accepted one.
  expect(await standing(firstHref as string)).toMatch(/accepted as\s*Main revision 1/i);
  refresh(view);
  expect(await standing(firstHref as string)).toMatch(/accepted as\s*Main revision 1/i);

  // The other result is positively retained, points at Main's revision and its own source, and offers no second publication.
  await user.click(await screen.findByRole("link", { name: /back to main/i }));
  await screen.findByRole("radiogroup", { name: /composition/i });
  await openResult(user, secondHref);
  const other = await standing(secondHref);
  expect(other).toMatch(/retained/i);
  expect(other).not.toMatch(/accepted as/i);
  expect(screen.getAllByRole("link").some((link) => link.getAttribute("href") === firstHref && /another result/i.test(link.textContent ?? ""))).toBe(true);
  expect(revisions()).toEqual(["/main/revisions/1"]);
});

test("the example project's result is shown as accepted as Main revision 1 with a link to it", async () => {
  const user = userEvent.setup();
  launch();
  await user.click(await within(await screen.findByRole("list", { name: "Projects" })).findByRole("button", { name: "Rain study" }));
  const region = within(await screen.findByRole("region", { name: "Acceptance" }));
  await waitFor(() => expect(region.getByRole("link", { name: "Main revision 1" }).getAttribute("href")).toBe("/main/revisions/1"));
  expect(region.getByText(/accepted as/i)).toBeVisible();
  expect(region.queryByText(/cannot be accepted|already has revision/i)).toBeNull();
});
