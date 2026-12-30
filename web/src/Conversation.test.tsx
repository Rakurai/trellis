import { beforeEach, expect, it, vi } from "vitest";
import { act as flush, fireEvent, render, screen } from "@testing-library/react";

import { Conversation } from "./Conversation";
import type { StudioState, Tab } from "./studio";

const STATE = { agent: true } as unknown as StudioState;
const tab = { id: "t1", title: "T", tip: null, pending: null, draft: null, replying: false } as Tab;

beforeEach(() => sessionStorage.clear());

it("keeps text typed while a send is in flight and clears only what was sent", async () => {
  let accept: () => void = () => {};
  const act = vi.fn(() => new Promise<void>((resolve) => { accept = resolve; }));
  render(<Conversation state={STATE} act={act} busy={false} saveDraft={vi.fn()} tab={tab} />);
  const box = screen.getByRole("textbox", { name: "Message Studio" });
  fireEvent.change(box, { target: { value: "first" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  fireEvent.change(box, { target: { value: "second" } });
  await flush(async () => accept());
  expect(box).toHaveValue("second");

});

it("clears the message once its send is accepted", async () => {
  const act = vi.fn(async () => {});
  render(<Conversation state={STATE} act={act} busy={false} saveDraft={vi.fn()} tab={tab} />);
  fireEvent.change(screen.getByRole("textbox", { name: "Message Studio" }), { target: { value: "hello" } });
  await flush(async () => fireEvent.click(screen.getByRole("button", { name: "Send" })));
  expect(screen.getByRole("textbox", { name: "Message Studio" })).toHaveValue("");
});

it("restores only the originating branch and project, including attachments that arrive after a switch", async () => {
  let resolve!: (response: Response) => void;
  vi.stubGlobal("fetch", () => new Promise<Response>(finish => { resolve = finish; }));
  const view = (path: string, id: string) =>
    <Conversation state={{...STATE, project: { path, name: path, adapter: "test", defaults: {}, settings: {} }}}
      act={vi.fn()} busy={false} saveDraft={vi.fn()} tab={{...tab,id}} />;
  const {rerender, container} = render(view("/a","one"));
  const box = () => screen.getByRole("textbox", {name:"Message Studio"});
  try {
    fireEvent.change(box(), {target:{value:"saved here"}});
    fireEvent.change(container.querySelector('input[type=file]')!, {target:{files:[new File(["a"],"reference.png")]}});
    rerender(view("/a","two"));
    expect(box()).toHaveValue("");
    rerender(view("/b","one"));
    expect(box()).toHaveValue("");
    fireEvent.change(box(), {target:{value:"other project"}});
    await flush(async()=>resolve(Response.json({name:"reference.png",id:"a1"})));
    expect(screen.queryByText("reference.png")).toBeNull();
    rerender(view("/a","one"));
    expect(box()).toHaveValue("saved here");
    expect(screen.getByText("reference.png")).toBeInTheDocument();
    rerender(view("/b","one"));
    expect(box()).toHaveValue("other project");
  } finally {
    vi.unstubAllGlobals();
  }
});
