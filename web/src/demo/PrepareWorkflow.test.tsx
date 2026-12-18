import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { DemoApp } from "./DemoApp";

/*
 * Preparing a reusable workflow on Main in the demo (#324, R1–R4), seen as an operator sees it: `DemoApp` over the tab's storage,
 * a refresh being a second render over the same storage, and a global `fetch` that fails the test if anything reaches it.
 *
 * What these tests fix is the operator's vocabulary from the approved spec, and a few semantic shapes; no sentence of copy:
 *   - the three roles are named Composition, Palette and Texture, and the draft names film grain and a seed;
 *   - each role is a radio group named by the role, one radio per local picture, with at least two to choose between;
 *   - grain and seed are numeric controls (a number field or a slider) named by what they affect;
 *   - the workflow's running order is an ordered list; the expected output is an image whose name says so;
 *   - a button whose name contains "example" fills the composer with the example description for the operator to send;
 *   - the existing "What this version will run" region is the review of what the draft would use;
 *   - supplying a workflow file uses the existing "Workflow file" input; the demo's known node types include LoadImage,
 *     FilmGrain and SaveImage, and a type outside its catalog is a missing resource;
 *   - in the demo the conversation is titled "Main" and the word Integration is not shown while no adaptation is in progress;
 *   - edits take effect and persist as they are made, with no separate save step.
 * The demo's own example draft, its pictures and its catalog are the implementor's; these tests supply their own workflow files.
 */

let network: ReturnType<typeof vi.fn>;

beforeEach(() => {
  window.sessionStorage.clear();
  window.history.replaceState(null, "", "/");
  network = vi.fn(() => Promise.reject(new Error("The demo reached the network.")));
  vi.stubGlobal("fetch", network);
});

afterEach(() => {
  expect(network).not.toHaveBeenCalled();
  vi.unstubAllGlobals();
});

type User = ReturnType<typeof userEvent.setup>;

const ROLES = ["Composition", "Palette", "Texture"] as const;
const UNAVAILABLE_CLAIM = /cannot (draft|run)|can't (draft|run)|unable to draft|not able to draft/i;

const launch = () => render(<DemoApp storage={window.sessionStorage} />);
const refresh = (view: ReturnType<typeof launch>) => {
  view.unmount();
  window.history.replaceState(null, "", "/");
  return launch();
};

async function startProject(user: User, title: string) {
  const field = await screen.findByRole("textbox", { name: "Project title" });
  await user.clear(field);
  await user.type(field, title);
  await user.click(screen.getByRole("button", { name: "Start project" }));
  await screen.findByRole("complementary", { name: "Conversation" });
}

const conversation = () => screen.getByRole("complementary", { name: "Conversation" });

/** Sends a message and waits until a reply has arrived and finished: the thread then holds more than the message alone. */
async function send(user: User, text: string) {
  const before = conversation().textContent?.length ?? 0;
  await user.type(await screen.findByRole("textbox", { name: "Message" }), text);
  await user.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(conversation().textContent?.length ?? 0).toBeGreaterThan(before + text.length));
  expect(screen.queryByRole("button", { name: "Stop reply" })).toBeNull();
}

/** The operator uses the example description exactly as offered, and sends it. */
async function sendExample(user: User) {
  await user.click(await screen.findByRole("button", { name: /example/i }));
  const composer = screen.getByRole("textbox", { name: "Message" }) as HTMLTextAreaElement;
  const description = composer.value;
  expect(description.trim()).not.toBe("");
  const before = conversation().textContent?.length ?? 0;
  await user.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(conversation().textContent?.length ?? 0).toBeGreaterThan(before + description.length));
  return description;
}

const slot = (role: string) => screen.findByRole("radiogroup", { name: new RegExp(role, "i") });
const radios = (group: HTMLElement) => within(group).getAllByRole("radio") as HTMLInputElement[];
const chosen = (group: HTMLElement) => radios(group).findIndex((radio) => radio.checked);

async function chooseImage(user: User, role: string, index: number) {
  await user.click(radios(await slot(role))[index] as HTMLElement);
}

/** What the operator has set, as indices and values: the choice in each slot, grain and the seed. */
async function settings() {
  const picks = [];
  for (const role of ROLES) picks.push(chosen(await slot(role)));
  return { picks, grain: numeric(/grain/i).value, seed: numeric(/seed/i).value };
}

/** A numeric control named by what it affects: a number field or a slider. */
function numeric(name: RegExp): HTMLInputElement {
  return (screen.queryByRole("spinbutton", { name }) ?? screen.getByRole("slider", { name })) as HTMLInputElement;
}

async function setNumber(user: User, name: RegExp, value: string) {
  const control = numeric(name);
  if (control.type === "range") {
    fireEvent.change(control, { target: { value } });
    return;
  }
  await user.clear(control);
  await user.type(control, value);
}

/** Keeps the seed the operator types: where a policy says how the seed is chosen, picks the one that is not a random draw. */
async function fixSeed(user: User, value: string) {
  const policy = screen.queryByRole("radiogroup", { name: /seed/i });
  if (policy) {
    const [keep] = within(policy).getAllByRole("radio", { name: /^(?!.*(random|draw))/i });
    await user.click(keep as HTMLElement);
  }
  await setNumber(user, /seed/i, value);
}

/** A UI-format workflow the test owns: three titled image inputs, film grain, optionally one more step, and a saved output. */
function workflowFile(extra: string[] = []): File {
  const nodes = [
    ...ROLES.map((title, index) => ({ id: index + 1, type: "LoadImage", title, inputs: [], outputs: [{ name: "IMAGE", type: "IMAGE", links: [] }] })),
    { id: 4, type: "FilmGrain", title: "Film grain", inputs: [], outputs: [], widgets_values: [0.2] },
    ...extra.map((type, index) => ({ id: 5 + index, type, title: type, inputs: [], outputs: [] })),
    { id: 9, type: "SaveImage", inputs: [], outputs: [] },
  ];
  return new File([JSON.stringify({ nodes, links: [] })], "grain-study.json", { type: "application/json" });
}

/** The operator supplies a workflow file. Where the screen asks for a further step to bring it in, the operator takes it. */
async function importWorkflow(user: User, file: File) {
  await user.upload(await screen.findByLabelText("Workflow file"), file);
  const go = screen.queryByRole("button", { name: /^(import|prepare|save version)/i });
  if (go) await user.click(go);
}

const isVisible = (element: HTMLElement) => {
  try {
    expect(element).toBeVisible();
    return true;
  } catch {
    return false;
  }
};
const shown = (pattern: RegExp) => screen.queryAllByText(pattern).filter(isVisible);

/** No retained result and no running work exist: preparing a draft starts nothing. */
function expectNothingStarted() {
  const places = screen.queryAllByRole("link").map((link) => link.getAttribute("href") ?? "");
  expect(places.filter((href) => /^\/(results|main\/revisions)\//.test(href))).toEqual([]);
  expect(shown(/\brunning\b|\binterrupted\b/i)).toEqual([]);
}

/** Opens every collapsed disclosure inside `area`, including ones that appear as others open. */
async function openDisclosures(user: User, area: HTMLElement) {
  for (let pass = 0; pass < 5; pass += 1) {
    const closed = within(area).queryAllByRole("button", { expanded: false });
    if (closed.length === 0) return;
    for (const control of closed) await user.click(control);
  }
}

test("empty Main leads with the conversation, an example description and a way to bring a workflow, and says nothing about Integration", async () => {
  const user = userEvent.setup();
  launch();
  await startProject(user, "Harbor lights");

  expect(within(conversation()).getByRole("heading", { name: "Main" })).toBeVisible();
  expect(screen.getByRole("button", { name: /example/i })).toBeVisible();
  expect(screen.getByLabelText("Workflow file")).toBeInTheDocument();
  expect(shown(/integration/i)).toEqual([]);
  expect(screen.queryByRole("link", { name: /integration/i })).toBeNull();
  expectNothingStarted();
});

test("a message that does not say what is wanted is answered with a question and drafts nothing", async () => {
  const user = userEvent.setup();
  launch();
  await startProject(user, "Harbor lights");

  await send(user, "a quiet harbor at night");

  const thread = conversation().textContent ?? "";
  expect(thread).toContain("?");
  expect(thread).not.toMatch(UNAVAILABLE_CLAIM);
  expect(screen.queryByRole("radiogroup")).toBeNull();
  expectNothingStarted();
});

test("the example description, once sent, prepares the three-input draft in running order, ready for images and with its expected output", async () => {
  const user = userEvent.setup();
  launch();
  await startProject(user, "Harbor lights");

  const description = await sendExample(user);
  for (const role of ROLES) expect(description).toMatch(new RegExp(role, "i"));
  expect(description).toMatch(/grain/i);

  for (const role of ROLES) {
    const group = await slot(role);
    expect(radios(group).length).toBeGreaterThanOrEqual(2);
    expect(chosen(group)).toBe(-1);
  }
  expect(numeric(/grain/i).value).not.toBe("");
  expect(await screen.findByRole("img", { name: /expected output/i })).toBeVisible();

  const order = screen
    .getAllByRole("list")
    .filter((list) => list.tagName === "OL")
    .map((list) => list.textContent ?? "")
    .find((text) => ROLES.every((role) => new RegExp(role, "i").test(text)) && /grain/i.test(text));
  expect(order).toBeDefined();
  const at = (pattern: RegExp) => (order ?? "").search(pattern);
  for (const role of ROLES) expect(at(new RegExp(role, "i"))).toBeLessThan(at(/grain/i));

  expect(conversation().textContent).not.toMatch(UNAVAILABLE_CLAIM);
  expectNothingStarted();
});

test("a supplied workflow prepares the same editable draft with no message sent", async () => {
  const user = userEvent.setup();
  launch();
  await startProject(user, "Harbor lights");
  const before = conversation().textContent;

  await importWorkflow(user, workflowFile());

  for (const role of ROLES) expect(chosen(await slot(role))).toBe(-1);
  expect(numeric(/grain/i)).toBeInTheDocument();
  expect(conversation().textContent).toBe(before);
  expectNothingStarted();
});

test("a resource the demo does not have is reported apart from the empty image slots, and filling the slots never replaces it", async () => {
  const user = userEvent.setup();
  launch();
  await startProject(user, "Harbor lights");

  await importWorkflow(user, workflowFile(["ColorMatchPlus"]));

  const groups = await Promise.all(ROLES.map((role) => slot(role)));
  const reported = () => shown(/ColorMatchPlus/);
  await waitFor(() => expect(reported().length).toBeGreaterThan(0));
  // The missing step is not part of any image slot, and the slots themselves still ask only for an image.
  for (const group of groups) {
    expect(group).not.toHaveTextContent("ColorMatchPlus");
    expect(chosen(group)).toBe(-1);
  }
  expect(reported().some((element) => groups.every((group) => !group.contains(element)))).toBe(true);

  for (const role of ROLES) await chooseImage(user, role, 0);

  // With every image supplied the step is still reported missing; nothing was swapped in for it.
  expect(reported().length).toBeGreaterThan(0);
  expectNothingStarted();
});

test("each reference is supplied and replaced on its own, from visually distinct local pictures", async () => {
  const user = userEvent.setup();
  launch();
  await startProject(user, "Harbor lights");
  await sendExample(user);

  for (const role of ROLES) {
    const group = await slot(role);
    const pictures = [...group.querySelectorAll("img")].map((picture) => picture.getAttribute("src") ?? "");
    expect(pictures.length).toBeGreaterThanOrEqual(2);
    expect(new Set(pictures).size).toBe(pictures.length);
    for (const source of pictures) expect(source).toMatch(/^(data|blob):/);
  }

  await chooseImage(user, "Composition", 0);
  await chooseImage(user, "Palette", 1);
  expect((await settings()).picks).toEqual([0, 1, -1]);

  await chooseImage(user, "Composition", 1);
  expect((await settings()).picks).toEqual([1, 1, -1]);

  await chooseImage(user, "Texture", 0);
  await chooseImage(user, "Palette", 0);
  expect((await settings()).picks).toEqual([1, 0, 0]);
  expectNothingStarted();
});

test("the review shows what the draft would use, with the seed and the number of renders as set, and starts nothing", async () => {
  const user = userEvent.setup();
  launch();
  await startProject(user, "Harbor lights");
  await sendExample(user);

  for (const role of ROLES) await chooseImage(user, role, 0);
  await setNumber(user, /grain/i, "0.4");
  await fixSeed(user, "0");

  const text = (await screen.findByRole("region", { name: /will run/i })).textContent ?? "";
  expect(text).toMatch(/\b1 render\b/);
  for (const role of ROLES) expect(text).toMatch(new RegExp(role, "i"));
  expect(text).toMatch(/grain\D{0,24}0?\.4\b/i);
  // Zero is the seed the operator typed: it is neither dropped nor read as an unset or random seed.
  expect(text).toMatch(/seed\D{0,24}\b0\b/i);
  expect(text).not.toMatch(/random/i);
  expectNothingStarted();
});

test("the operator's choices, grain and seed are kept across a refresh and across switching projects, and Reset demo discards them", async () => {
  const user = userEvent.setup();
  const view = launch();
  await startProject(user, "Harbor lights");
  await sendExample(user);
  await chooseImage(user, "Composition", 1);
  await chooseImage(user, "Palette", 0);
  await setNumber(user, /grain/i, "0.4");
  await fixSeed(user, "0");
  const kept = await settings();
  expect(kept.picks).toEqual([1, 0, -1]);
  expect(kept.seed).toBe("0");

  refresh(view);
  expect(await settings()).toEqual(kept);

  const side = within(await screen.findByRole("navigation", { name: "Project sidebar" }));
  await user.click(side.getByRole("button", { name: "All projects" }));
  await user.click(within(await screen.findByRole("list", { name: "Projects" })).getByRole("button", { name: "Rain study" }));
  await user.click(within(await screen.findByRole("navigation", { name: "Project sidebar" })).getByRole("button", { name: "All projects" }));
  await user.click(within(await screen.findByRole("list", { name: "Projects" })).getByRole("button", { name: "Harbor lights" }));
  expect(await settings()).toEqual(kept);

  await user.click(within(screen.getByRole("region", { name: "Demo session" })).getByRole("button", { name: "Reset demo" }));
  await screen.findByRole("list", { name: "Projects" });
  expect(screen.queryByRole("button", { name: "Harbor lights" })).toBeNull();
});

test("the populated example reads as everyday Main: no Integration wording, record counts or evaluation vocabulary until asked for, and its picture stays", async () => {
  const user = userEvent.setup();
  launch();
  await user.click(within(await screen.findByRole("list", { name: "Projects" })).getByRole("button", { name: "Rain study" }));
  await screen.findByRole("complementary", { name: "Conversation" });

  expect(within(conversation()).getByRole("heading", { name: "Main" })).toBeVisible();
  expect(conversation().textContent).not.toMatch(UNAVAILABLE_CLAIM);

  const views = async () => {
    await user.click(within(await screen.findByRole("navigation", { name: "Project sidebar" })).getByRole("link", { name: /^Main/ }));
    await screen.findByRole("main");
  };
  // The picture is the page's first content, so its presence shows the page has loaded before anything is judged absent.
  const everyday = async () => {
    const area = screen.getByRole("main");
    const lake = await within(area).findByRole("img", { name: "Output 1" });
    expect(shown(/integration/i)).toEqual([]);
    expect(shown(/records? of the/i)).toEqual([]);
    expect(shown(/evaluation version/i)).toEqual([]);
    expect(lake).toBeVisible();
    expect(lake.getAttribute("src")).toMatch(/^data:/);
    return area;
  };

  // The retained result the example opens on, then Main itself.
  await screen.findByRole("region", { name: "Iteration" });
  const result = await everyday();
  expect(within(result).getAllByRole("img", { name: "Output 1" })).toHaveLength(1);
  expect(within(result).queryByLabelText("Identity")).toBeNull();
  await openDisclosures(user, result);
  const identity = within(result).getByLabelText("Identity").textContent;
  expect(identity).toBeTruthy();
  expect(shown(/evaluation version/i).length).toBeGreaterThan(0);
  expect(within(result).getByLabelText("Identity")).toHaveTextContent(identity ?? "");

  await views();
  const main = await everyday();
  await openDisclosures(user, main);
  expect(shown(/evaluation version/i).length).toBeGreaterThan(0);
});
