import { renderProject as render } from "./renderProject";
import { beforeEach, expect, it, vi } from "vitest";
import { act as flush, fireEvent, screen } from "@testing-library/react";

import { AttachmentCount, Conversation } from "./Conversation";
import type { Act, StudioState, Tab } from "./studio";

type Entry = NonNullable<Tab["thread"]>["entries"][number];
type Selected = import("./pictureData").Picture;
const drawer = vi.hoisted(() => ({ selected: [] as Selected[] }));
vi.mock("./Pictures", () => ({ usePictures: () => ({ selected: drawer.selected }) }));

const STATE: StudioState = {
  agent: true,
  service: false,
  project: null,
  active: "t1",
  changes: [],
  activity: [],
  errors: [],
  tabs: [],
  workspaces: [],
  suggested_directory: "",
  limits: {},
  adapters: [],
  description: {},
};
const tab: Tab = { id: "t1", title: "T", tip: null, pending: null, draft: null, replying: false, external: false };
const source = (name: string) => ({ path: "/p/" + name + ".png", kind: "preview" as const, workspace: "w1" });
const picture = (name: string): Selected => ({ ...source(name), label: name });
const operator: Entry = {
  kind: "operator",
  id: "o1",
  text: "make it warmer",
  attachments: [],
  sent_at: "2026-01-01T00:00:00Z",
};
const reply = (id: string, state: "streaming" | "completed"): Extract<Entry, { kind: "agent" }> => ({
  kind: "agent",
  id,
  message_id: "m" + id,
  text: "ok",
  state,
  failure: null,
});
const withEntries = (entries: Entry[], more: Partial<Tab> = {}): Tab => ({
  ...tab,
  ...more,
  thread: { id: "th", branch: "t1", parent: null, shared: 0, revision: 0, entries },
});
const box = () => screen.getByRole("textbox", { name: "Message Studio" });
const type = (text: string) => fireEvent.change(box(), { target: { value: text } });
const send = () => flush(async () => fireEvent.click(screen.getByRole("button", { name: "Send" })));
const view = (act: Act, current = tab, project = "/a") => (
  <Conversation
    state={{ ...STATE, project: { path: project, name: project, adapter: "test", defaults: {}, settings: {} } }}
    act={act}
    busy={false}
    saveDraft={vi.fn()}
    tab={current}
  />
);

beforeEach(() => {
  sessionStorage.clear();
  drawer.selected = [];
});

it("keeps text typed while a send is in flight and clears only what was sent", async () => {
  let accept: () => void = () => {};
  const act = vi.fn(
    () =>
      new Promise<void>((resolve) => {
        accept = resolve;
      }),
  );
  render(<Conversation state={STATE} act={act} busy={false} saveDraft={vi.fn()} tab={tab} />);
  type("first");
  await send();
  type("second");
  await flush(async () => accept());
  expect(box()).toHaveValue("second");
});

it("clears the message once its send is accepted", async () => {
  const act = vi.fn(async () => {});
  render(<Conversation state={STATE} act={act} busy={false} saveDraft={vi.fn()} tab={tab} />);
  type("hello");
  await send();
  expect(box()).toHaveValue("");
});

it("restores only the originating branch and project, including attachments that arrive after a switch", async () => {
  let resolve!: (response: Response) => void;
  vi.stubGlobal(
    "fetch",
    () =>
      new Promise<Response>((finish) => {
        resolve = finish;
      }),
  );
  const at = (path: string, id: string) => view(vi.fn(), { ...tab, id }, path);
  const { rerender, container } = render(at("/a", "one"));
  try {
    type("saved here");
    fireEvent.change(container.querySelector("input[type=file]")!, {
      target: { files: [new File(["a"], "reference.png")] },
    });
    rerender(at("/a", "two"));
    expect(box()).toHaveValue("");
    rerender(at("/b", "one"));
    expect(box()).toHaveValue("");
    type("other project");
    await flush(async () => resolve(Response.json({ name: "reference.png", id: "a1" })));
    expect(screen.queryByText("reference.png")).toBeNull();
    rerender(at("/a", "one"));
    expect(box()).toHaveValue("saved here");
    expect(screen.getByText("reference.png")).toBeInTheDocument();
    rerender(at("/b", "one"));
    expect(box()).toHaveValue("other project");
  } finally {
    vi.unstubAllGlobals();
  }
});

it("returns a refused message to an untouched composer", async () => {
  const act = vi.fn(async () => {
    throw new Error("Not accepted.");
  });
  render(view(act));
  type("try this");
  await send();
  expect(box()).toHaveValue("try this");
  expect(screen.getByText("Not accepted.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Restore unsent message" })).toBeNull();
});

it("keeps newer typing after a refusal and recovers the failed message on request", async () => {
  let refuse: (error: Error) => void = () => {};
  const act = vi.fn(
    () =>
      new Promise<void>((_, reject) => {
        refuse = reject;
      }),
  );
  render(view(act));
  type("failed idea");
  await send();
  type("newer idea");
  await flush(async () => refuse(new Error("Not accepted.")));
  expect(box()).toHaveValue("newer idea");
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Swap with unsent message" }));
  expect(box()).toHaveValue("failed idea");
  expect(screen.getByText(/newer idea/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
});

it("lets a refusal land in the original branch after the operator switched away and typed again", async () => {
  let refuse: (error: Error) => void = () => {};
  const act = vi.fn(
    () =>
      new Promise<void>((_, reject) => {
        refuse = reject;
      }),
  );
  const at = (id: string) => view(act, { ...tab, id });
  const { rerender } = render(at("one"));
  type("sent from one");
  await send();
  rerender(at("two"));
  rerender(at("one"));
  type("typed after return");
  await flush(async () => refuse(new Error("Not accepted.")));
  expect(box()).toHaveValue("typed after return");
  rerender(at("two"));
  expect(box()).toHaveValue("");
  expect(screen.queryByRole("button", { name: "Restore unsent message" })).toBeNull();
  rerender(at("one"));
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Swap with unsent message" }));
  expect(box()).toHaveValue("sent from one");
  fireEvent.click(screen.getByRole("button", { name: "Swap with unsent message" }));
  expect(box()).toHaveValue("typed after return");
});

it("keeps uploads and picture exclusions with their own message across a swap and sends the chosen one alone", async () => {
  let refuse: (error: Error) => void = () => {};
  const act = vi.fn(
    () =>
      new Promise<void>((_, reject) => {
        refuse = reject;
      }),
  );
  drawer.selected = [picture("a"), picture("b")];
  vi.stubGlobal("fetch", async () => Response.json({ name: "first.png", id: "u1" }));
  try {
    const { container } = render(view(act));
    await flush(async () =>
      fireEvent.change(container.querySelector("input[type=file]")!, {
        target: { files: [new File(["a"], "first.png")] },
      }),
    );
    fireEvent.click(screen.getByLabelText("Remove b from message"));
    type("first");
    await send();
    type("second");
    await flush(async () => refuse(new Error("Refused")));
    fireEvent.click(screen.getByRole("button", { name: "Swap with unsent message" }));
    expect(box()).toHaveValue("first");
    expect(screen.getByText("first.png")).toBeInTheDocument();
    expect(screen.queryByText("b")).toBeNull();
    act.mockImplementation(async () => {});
    await send();
    expect(act).toHaveBeenLastCalledWith("send", {
      tab: "t1",
      text: "first",
      attachments: ["u1"],
      pictures: [source("a")],
      basis: null,
    });
    fireEvent.click(screen.getByRole("button", { name: "Restore unsent message" }));
    expect(box()).toHaveValue("second");
    expect(screen.queryByText("first.png")).toBeNull();
    expect(screen.getByText("b")).toBeInTheDocument();
  } finally {
    vi.unstubAllGlobals();
  }
});

it("keeps the parked message when the chosen draft is refused again", async () => {
  let refuse!: (error: Error) => void;
  const act = vi.fn(
    () =>
      new Promise<void>((_, reject) => {
        refuse = reject;
      }),
  );
  sessionStorage.setItem(
    'unsent:["/a","t1"]',
    JSON.stringify({ text: "chosen", files: [], failed: { text: "parked", files: [] } }),
  );
  render(view(act));
  await send();
  expect(box()).toBeDisabled();
  await flush(async () => refuse(new Error("Refused")));
  expect(box()).toHaveValue("chosen");
  fireEvent.click(screen.getByRole("button", { name: "Swap with unsent message" }));
  expect(box()).toHaveValue("parked");
});

it("sends the included pictures in order, honors a removal, and includes them again for the next message", async () => {
  drawer.selected = ["a", "b", "c", "d"].map(picture);
  const act = vi.fn(async () => {});
  render(view(act));
  expect(screen.getAllByText(/^[abcd]$/)).toHaveLength(4);
  fireEvent.click(screen.getByLabelText("Remove b from message"));
  expect(screen.queryByText("b")).toBeNull();
  type("compare");
  await send();
  expect(act).toHaveBeenLastCalledWith("send", {
    tab: "t1",
    text: "compare",
    attachments: [],
    pictures: ["a", "c", "d"].map(source),
    basis: null,
  });
  expect(screen.getByText("b")).toBeInTheDocument();
  type("again");
  await send();
  expect(act).toHaveBeenLastCalledWith(
    "send",
    expect.objectContaining({ pictures: ["a", "b", "c", "d"].map(source) }),
  );
});

it("forgets an exclusion when the picture leaves the drawer", () => {
  drawer.selected = [picture("a")];
  const { rerender } = render(view(vi.fn()));
  fireEvent.click(screen.getByLabelText("Remove a from message"));
  drawer.selected = [];
  rerender(view(vi.fn()));
  drawer.selected = [picture("a")];
  rerender(view(vi.fn()));
  expect(screen.getByText("a")).toBeInTheDocument();
});

it("shows the pictures a sent message referenced and keeps them when the drawer changes", () => {
  const sent: Entry = { ...operator, pictures: [{ path: "/gone.png", label: "Red kite", kind: "output" }] };
  drawer.selected = [picture("other")];
  render(view(vi.fn(), withEntries([sent])));
  expect(screen.getByRole("link", { name: "Red kite" })).toHaveAttribute("href", "/api/file?path=%2Fgone.png&project=%2Fexample");
});

it("keeps an unanswered decision in the chat as the reply ends, however it ends", () => {
  const question = "Keep the exact edits or replace them?";
  const pending = { ...reply("r1", "streaming"), text: "", question };
  const { rerender } = render(view(vi.fn(), withEntries([operator, pending], { replying: true })));
  expect(screen.getByText(question)).toBeVisible();
  expect(screen.getByRole("button", { name: "Stop" })).toBeEnabled();
  for (const state of ["completed", "stopped", "failed"] as const) {
    rerender(view(vi.fn(), withEntries([operator, { ...pending, state }])));
    expect(screen.getByText(question)).toBeVisible();
  }
});

it("stops the reply that is actually streaming, not just the last entry", async () => {
  const act = vi.fn(async () => {});
  render(view(act, withEntries([operator, reply("r1", "streaming"), { ...operator, id: "o2" }], { replying: true })));
  await flush(async () => fireEvent.click(screen.getByRole("button", { name: "Stop" })));
  expect(act).toHaveBeenCalledWith("stop_reply", { tab: "t1", id: "r1" });
});

const edited = (summary: string) =>
  withEntries([operator, reply("r1", "completed")], {
    draft: { draft_id: "d1", revision: 3, source: { kind: "instruction" }, context: "" },
    undo: { draft_id: "d1", revision: 3, summary, reply_id: "r1" },
  });

it("offers Undo for the agent's current revision and reports a refused undo", async () => {
  const act = vi.fn(async () => {
    throw new Error("The draft changed.");
  });
  render(view(act, edited("Raised steps")));
  expect(screen.getByText(/Raised steps/)).toBeInTheDocument();
  await flush(async () => fireEvent.click(screen.getByRole("button", { name: "Undo" })));
  expect(act).toHaveBeenCalledWith("undo_edit", { tab: "t1", draft_id: "d1", revision: 3 });
  expect(screen.getByText("The draft changed.")).toBeInTheDocument();
});

it("shows the edit but withdraws Undo once the draft moved on", () => {
  const moved = {
    ...edited("Raised steps"),
    draft: { draft_id: "d1", revision: 4, source: { kind: "instruction" }, context: "" },
  };
  render(view(vi.fn(), moved));
  expect(screen.getByText(/Raised steps/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
});

it("refuses a second send while a failure awaits recovery and never sends two messages as one", async () => {
  let refuse!: (error: Error) => void;
  const act = vi.fn(
    () =>
      new Promise<void>((_, reject) => {
        refuse = reject;
      }),
  );
  drawer.selected = [{ path: "/p/a.png", label: "a", kind: "reference", change: "c2" }, picture("b")];
  const { rerender } = render(view(act));
  fireEvent.click(screen.getByLabelText("Remove b from message"));
  type("first");
  await send();
  drawer.selected = [picture("c")];
  rerender(view(act));
  type("second");
  await flush(async () => refuse(new Error("Refused")));
  await send();
  expect(act).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("button", { name: "Swap with unsent message" }));
  act.mockImplementation(async () => {});
  await send();
  expect(act).toHaveBeenLastCalledWith("send", {
    tab: "t1",
    text: "first",
    attachments: [],
    pictures: [{ path: "/p/a.png", kind: "reference", change: "c2" }],
    basis: null,
  });
});

it("offers a previous page's pending message without replaying it", async () => {
  const act = vi.fn(async () => {});
  sessionStorage.setItem(
    'unsent:["/a","t1"]',
    JSON.stringify({
      text: "later",
      files: [],
      pending: { text: "pending", files: [{ id: "uploaded", name: "sky.png" }], pictures: [picture("a")] },
    }),
  );
  render(view(act));
  expect(box()).toHaveValue("later");
  fireEvent.click(screen.getByRole("button", { name: "Swap with unsent message" }));
  expect(box()).toHaveValue("pending");
  expect(screen.getByText("sky.png")).toBeInTheDocument();
  expect(act).not.toHaveBeenCalled();
  await send();
  expect(act).toHaveBeenCalledWith(
    "send",
    expect.objectContaining({ text: "pending", attachments: ["uploaded"], pictures: [source("a")] }),
  );
});

it("sends the displayed draft basis rather than the branch tip", async () => {
  const act = vi.fn(async () => {});
  render(
    view(act, {
      ...tab,
      tip: "new",
      draft: { draft_id: "d", revision: 1, source: { kind: "instruction" }, context: "", parent: "base" },
    }),
  );
  expect(screen.getByText("From base")).toBeVisible();
  type("Look again");
  await send();
  expect(act).toHaveBeenCalledWith("send", expect.objectContaining({ basis: "base" }));
});

it("keeps an upload with its chosen message across a switch and a refusal", async () => {
  let upload!: (response: Response) => void;
  let refuse!: (error: Error) => void;
  vi.stubGlobal(
    "fetch",
    () =>
      new Promise<Response>((resolve) => {
        upload = resolve;
      }),
  );
  const act = vi.fn(
    () =>
      new Promise<void>((_, reject) => {
        refuse = reject;
      }),
  );
  try {
    const { rerender, container } = render(view(act));
    type("first");
    await send();
    type("second");
    fireEvent.change(container.querySelector("input[type=file]")!, {
      target: { files: [new File(["x"], "second.png")] },
    });
    rerender(view(act, { ...tab, id: "other" }));
    await flush(async () => refuse(new Error("Refused")));
    rerender(view(act));
    const swap = () => screen.getByRole("button", { name: "Swap with unsent message" });
    expect(swap()).toBeDisabled();
    await flush(async () => upload(Response.json({ id: "u", name: "second.png" })));
    expect(screen.getByText("second.png")).toBeVisible();
    fireEvent.click(swap());
    expect(box()).toHaveValue("first");
    expect(screen.queryByText("second.png")).toBeNull();
    fireEvent.click(swap());
    expect(box()).toHaveValue("second");
    expect(screen.getByText("second.png")).toBeVisible();
  } finally {
    vi.unstubAllGlobals();
  }
});

it("does not replay a pending message on a fresh page or enable Send before a check", async () => {
  sessionStorage.setItem(
    'unsent:["/a","t1"]',
    JSON.stringify({ text: "", files: [], pending: { text: "check", files: [] } }),
  );
  const act = vi.fn(async () => {});
  render(view(act));
  expect(screen.getByText(/Check the thread/)).toBeVisible();
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  expect(act).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Keep current" }));
  await send();
  expect(act).toHaveBeenCalledWith("send", expect.objectContaining({ text: "check", basis: null }));
});

it("counts only the outgoing branch attachments and preserves direct uploads after clearing the tray", async () => {
  const act = vi.fn(async () => {});
  drawer.selected = [picture("a"), picture("b"), picture("c")];
  const composer = () => <>
    <AttachmentCount project="/a" branch={tab.id} />
    {view(act)}
  </>;
  vi.stubGlobal("fetch", async () => Response.json({ name: "direct.png", id: "direct" }));
  try {
    const { container, rerender } = render(composer());
    fireEvent.click(screen.getByLabelText("Remove b from message"));
    await flush(async () => fireEvent.change(container.querySelector("input[type=file]")!, {
      target: { files: [new File(["a"], "direct.png")] },
    }));
    expect(screen.getByLabelText(/message attachment/)).toHaveTextContent("3");
    drawer.selected = [];
    rerender(composer());
    expect(screen.getByLabelText(/message attachment/)).toHaveTextContent("1");
    type("inspect this");
    await send();
    expect(act).toHaveBeenCalledWith("send", { tab: tab.id, text: "inspect this", basis: null, pictures: [], attachments: ["direct"] });
  } finally {
    vi.unstubAllGlobals();
  }
});
