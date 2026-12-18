import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { DemoApp } from "./DemoApp";

/*
 * What the operator does in the demo, shared by its journey tests: `DemoApp` over the tab's storage, a refresh being a second render
 * over the same storage, and a global `fetch` that fails the test if anything reaches it. The names are the demo's own
 * (radio groups per role, numeric grain and seed, the approve and accept buttons, the result and acceptance regions).
 */

export type User = ReturnType<typeof userEvent.setup>;

export const ROLES = ["Composition", "Palette", "Texture"] as const;

/** Starts each test with an empty tab and fails it if the demo reaches the network. Call once at the top of a test file. */
export function guardNetwork() {
  let network: ReturnType<typeof vi.fn>;
  beforeEach(() => {
    ticking.clear();
    window.sessionStorage.clear();
    window.history.replaceState(null, "", "/");
    network = vi.fn(() => Promise.reject(new Error("The demo reached the network.")));
    vi.stubGlobal("fetch", network);
  });
  afterEach(() => {
    expect(network).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });
}

/*
 * The demo's clock, in the test's hands. Simulated exploration and adaptation bring one iteration for each call the demo's session
 * has asked this clock to make (`clock.every(callback)` returns the function that cancels it), so a test decides exactly when
 * work arrives and never sleeps. A demo that is closed or has nothing running holds no callback here.
 */
const ticking = new Set<() => void>();
const clock = {
  every: (callback: () => void) => {
    ticking.add(callback);
    return () => void ticking.delete(callback);
  },
};

/** Lets `count` simulated iterations arrive, one at a time. */
export async function arrive(count = 1) {
  for (let each = 0; each < count; each += 1) {
    await act(async () => {
      for (const callback of [...ticking]) callback();
    });
  }
}

export const launch = () => {
  // `clock` is the demo entry's one new input; it is passed as a plain object so this module typechecks before the entry takes it.
  const props = { storage: window.sessionStorage, clock };
  return render(<DemoApp {...props} />);
};

export const refresh = (view: ReturnType<typeof launch>) => {
  const where = window.location.pathname;
  view.unmount();
  window.history.replaceState(null, "", where);
  return launch();
};

export const conversation = () => screen.getByRole("complementary", { name: "Conversation" });

export async function startProject(user: User, title: string) {
  const field = await screen.findByRole("textbox", { name: "Project title" });
  await user.clear(field);
  await user.type(field, title);
  await user.click(screen.getByRole("button", { name: "Start project" }));
  await screen.findByRole("complementary", { name: "Conversation" });
}

/** The operator uses the example description exactly as offered, and sends it. */
export async function sendExample(user: User) {
  await user.click(await screen.findByRole("button", { name: /example/i }));
  const before = conversation().textContent?.length ?? 0;
  await user.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(conversation().textContent?.length ?? 0).toBeGreaterThan(before));
  await screen.findByRole("radiogroup", { name: /composition/i });
}

export const slot = (role: string) => screen.findByRole("radiogroup", { name: new RegExp(role, "i") });

export async function chooseImage(user: User, role: string, index: number) {
  await user.click(within(await slot(role)).getAllByRole("radio")[index] as HTMLElement);
}

function numeric(name: RegExp): HTMLInputElement {
  return (screen.queryByRole("spinbutton", { name }) ?? screen.getByRole("slider", { name })) as HTMLInputElement;
}

export async function setNumber(user: User, name: RegExp, value: string) {
  const control = numeric(name);
  if (control.type === "range") {
    fireEvent.change(control, { target: { value } });
    return;
  }
  await user.clear(control);
  await user.type(control, value);
}

/** Keeps the seed the operator types: where a policy says how the seed is chosen, picks the one that is not a random draw. */
export async function fixSeed(user: User, value: string) {
  const policy = screen.queryByRole("radiogroup", { name: /seed/i });
  if (policy) {
    const [keep] = within(policy).getAllByRole("radio", { name: /^(?!.*(random|draw))/i });
    await user.click(keep as HTMLElement);
  }
  await setNumber(user, /seed/i, value);
}

export async function chooseSampler(user: User) {
  const select = screen.getByRole("combobox", { name: /sampler/i }) as HTMLSelectElement;
  const other = [...select.options].find((option) => option.value !== select.value);
  expect(other).toBeDefined();
  await user.selectOptions(select, (other as HTMLOptionElement).value);
}

/** The draft, filled in: one image for each role and a seed the operator typed. */
export async function prepare(user: User, picks: [number, number, number], seed: string) {
  for (const [index, role] of ROLES.entries()) await chooseImage(user, role, picks[index] as number);
  await fixSeed(user, seed);
}

export const enabled = (name: RegExp) => screen.queryAllByRole("button", { name }).filter((button) => !(button as HTMLButtonElement).disabled);
export const approvals = () => enabled(/approve/i);
/** Enabled acceptance actions: buttons whose name says accept that are not toggle cards, so a card's own words never count as an action. */
export const acceptActions = () => enabled(/accept/i).filter((button) => !button.hasAttribute("aria-pressed"));

/** Approves the prepared draft and waits for the result it leaves the operator on. */
export async function approve(user: User) {
  const [button] = approvals();
  expect(button).toBeDefined();
  await user.click(button as HTMLElement);
  return within(await screen.findByRole("region", { name: "Result" }));
}

const hrefs = (links: HTMLElement[], pattern: RegExp) => [...new Set(links.map((link) => link.getAttribute("href") ?? "").filter((href) => pattern.test(href)))];

/** The results Main's strip lists, by address. Only the strip counts: other links to a result are not another result. */
export const results = () => hrefs(screen.queryAllByRole("region", { name: "Results" }).flatMap((strip) => within(strip).queryAllByRole("link")), /^\/results\//);

/** The Main revisions the workspace links to, by address. */
export const revisions = () => hrefs(screen.queryAllByRole("link"), /^\/main\/revisions\//);

/** The highest Main revision the workspace links to, or 0 while Main is empty. */
export const latestRevision = () => Math.max(0, ...revisions().map((href) => Number(href.slice(href.lastIndexOf("/") + 1))));

export async function backToMain(user: User) {
  await user.click(await screen.findByRole("link", { name: /back to main/i }));
  await screen.findByRole("radiogroup", { name: /composition/i });
}

/** A project whose first result is accepted as Main 1, the operator back on Main's working place. */
export async function establish(user: User, seed = "0") {
  await startProject(user, "Harbor lights");
  await sendExample(user);
  await prepare(user, [0, 0, 0], seed);
  const first = await approve(user);
  const picture = outputPicture(first);
  const [href] = results();
  await user.click(first.getAllByRole("button", { name: /accept/i })[0] as HTMLElement);
  await waitFor(() => expect(latestRevision()).toBe(1));
  await atMain(user);
  return { href: href as string, picture };
}

/** Back on Main's working place from wherever the operator is. */
export async function atMain(user: User) {
  const back = screen.queryByRole("link", { name: /back to main/i });
  if (back) await user.click(back);
  await screen.findByRole("radiogroup", { name: /composition/i });
}

/** Every picture on screen, by source. */
export const shown = () => screen.queryAllByRole("img").map((image) => image.getAttribute("src") ?? "");

/** The one enabled button of that name. */
export const only = (name: RegExp) => {
  const found = enabled(name);
  expect(found, `one enabled ${name}`).toHaveLength(1);
  return found[0] as HTMLElement;
};

/** Presses `button` and returns the address of the one result it added. */
export async function run(user: User, button: HTMLElement) {
  const before = results();
  await user.click(button);
  await waitFor(() => expect(results()).toHaveLength(before.length + 1));
  return results().find((href) => !before.includes(href)) as string;
}

/** Opens the result the working place lists at `href`, as the operator would from Main. */
export async function openResult(user: User, href: string) {
  const link = screen.getAllByRole("link").find((each) => each.getAttribute("href") === href);
  expect(link).toBeDefined();
  await user.click(link as HTMLElement);
  return within(await screen.findByRole("region", { name: "Result" }));
}

/** The single picture the result page shows for its output, which is shown once. */
export function outputPicture(result: ReturnType<typeof within>) {
  const [picture, ...rest] = result.getAllByRole("img", { name: "Output 1" });
  expect(rest).toEqual([]);
  expect(picture?.getAttribute("src")).toMatch(/^data:/);
  return picture?.getAttribute("src") ?? "";
}

/** Opens every collapsed disclosure inside `area`, including ones that appear as others open. */
export async function openDisclosures(user: User, area: HTMLElement) {
  for (let pass = 0; pass < 5; pass += 1) {
    const closed = within(area).queryAllByRole("button", { expanded: false });
    if (closed.length === 0) return;
    for (const control of closed) await user.click(control);
  }
}

/** What a result's card says about the input `role` and the settings, with the exact identities opened. */
export async function recorded(user: User, result: ReturnType<typeof within>, role = "Composition") {
  const card = await result.findByRole("region", { name: "Iteration" });
  const filename = within(card).getByRole("listitem", { name: role }).textContent;
  await openDisclosures(user, card);
  const identity = within(card).queryAllByText(new RegExp(`^${role}\\s+\\S+$`)).map((each) => each.textContent);
  return { filename, identity, settings: within(card).getByRole("list", { name: "Settings" }).textContent ?? "" };
}

/** Types `text` into the open conversation's composer and sends it, then waits for the reply to have been written and finished. */
export async function say(user: User, text: string) {
  const before = conversation().textContent?.length ?? 0;
  await user.type(within(conversation()).getByRole("textbox", { name: "Message" }), text);
  await user.click(within(conversation()).getByRole("button", { name: "Send" }));
  await waitFor(() => {
    expect(conversation().textContent?.length ?? 0).toBeGreaterThan(before + text.length);
    expect(within(conversation()).queryByRole("button", { name: /stop reply/i })).toBeNull();
  });
}

/** The words that head the open conversation: what it is about. */
export const subject = () => within(conversation()).getByRole("heading", { level: 2 }).textContent ?? "";

/** The unsent text in the open conversation's composer. */
export const unsent = () => (within(conversation()).getByRole("textbox", { name: "Message" }) as HTMLTextAreaElement).value;

/** Main 1 accepted, a red tint applied (Main 2), then Texture removed by asking in the conversation and applying (Main 3). */
export async function reachMain3(user: User) {
  const first = await establish(user);
  await user.click(screen.getByRole("button", { name: /red tint/i }));
  const tintedHref = await run(user, only(/apply and run/i));
  await say(user, "Remove the Texture.");
  await screen.findByRole("button", { name: /apply and run/i });
  const removedHref = await run(user, only(/apply and run/i));
  await waitFor(() => expect(latestRevision()).toBe(3));
  return { firstHref: first.href, tintedHref, removedHref };
}

/** The picture a Main result carries, read from its page and left again. */
export async function pictureAt(user: User, href: string) {
  const picture = outputPicture(await openResult(user, href));
  await atMain(user);
  return picture;
}

/** Back on Main's working place from a fork or an Integration, through the sidebar. */
export async function openMainPlace(user: User) {
  await user.click(within(screen.getByRole("navigation", { name: "Project sidebar" })).getByRole("link", { name: /next version/i }));
  await screen.findByRole("radiogroup", { name: /composition/i });
}

/** Opens the result at `href` (reached from Main's strip) and branches from it. Returns once the new fork's brief is on screen. */
export async function branchFrom(user: User, href: string) {
  const result = await openResult(user, href);
  await user.click(result.getByRole("button", { name: "Branch from here" }));
  return within(await screen.findByRole("region", { name: /brief/i }));
}

/** The cards listed in the region named `area`: toggle buttons that say which one is selected. */
const cardsIn = (area: RegExp) => {
  const region = screen.queryByRole("region", { name: area });
  return region ? within(region).queryAllByRole("button").filter((button) => button.hasAttribute("aria-pressed")) : [];
};
export const explored = () => cardsIn(/exploration results/i);
export const adapted = () => cardsIn(/candidates/i);

/** The first card in `area` whose name matches. */
export function card(area: RegExp, name: RegExp) {
  const found = cardsIn(area).filter((button) => name.test(button.getAttribute("aria-label") ?? button.textContent ?? ""));
  expect(found.length, `a card named ${name}`).toBeGreaterThan(0);
  return found[0] as HTMLElement;
}

/** The scripted findings, by the plain words their cards carry: glass alone, rain alone, and rain with glass. */
export const GLASS = /^(?!.*rain).*glass/i;
export const RAIN = /^(?!.*glass).*rain/i;
export const BOTH = /^(?=.*rain)(?=.*glass)/i;

/** The selected card's detail and the comparison it sits in, as the operator reads them. */
export const selected = () => within(screen.getByRole("region", { name: /selected result/i }));
export const compared = () =>
  within(screen.getByRole("region", { name: /compar/i }))
    .getAllByRole("img")
    .map((image) => image.getAttribute("src") ?? "");

const workInProgress = () => within(screen.getByRole("main")).queryByRole("button", { name: /stop/i });

/** Approves the brief on screen and waits for the work to show as in progress, with nothing arrived yet. */
export async function approveWork(user: User) {
  const brief = within(screen.getByRole("region", { name: /brief|adaptation/i }));
  const [button] = brief.queryAllByRole("button", { name: /approve/i }).filter((each) => !(each as HTMLButtonElement).disabled);
  expect(button, "an enabled approve").toBeDefined();
  await user.click(button as HTMLElement);
  await screen.findByRole("region", { name: /progress/i });
  expect(workInProgress()).not.toBeNull();
}

/** Lets iterations arrive until `ready` holds. */
export async function arriveUntil(ready: () => boolean, limit = 12) {
  for (let each = 0; each < limit && !ready(); each += 1) await arrive();
  expect(ready()).toBe(true);
}

/** Lets the running work finish: its stop control goes once nothing remains. */
export async function finish(limit = 20) {
  await arriveUntil(() => workInProgress() === null, limit);
}

/** The address a selected card's "open result" link goes to. */
export const openingOf = () => selected().getByRole("link", { name: /open.*result|full result/i }).getAttribute("href") ?? "";
