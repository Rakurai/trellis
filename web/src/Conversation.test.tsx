import { beforeEach, expect, it, vi } from "vitest";
import { act as flush, fireEvent, render, screen } from "@testing-library/react";

import { Conversation, hasUnsent } from "./Conversation";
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
  expect(hasUnsent("t1")).toBe(true);
});

it("clears the message once its send is accepted", async () => {
  const act = vi.fn(async () => {});
  render(<Conversation state={STATE} act={act} busy={false} saveDraft={vi.fn()} tab={tab} />);
  fireEvent.change(screen.getByRole("textbox", { name: "Message Studio" }), { target: { value: "hello" } });
  await flush(async () => fireEvent.click(screen.getByRole("button", { name: "Send" })));
  expect(hasUnsent("t1")).toBe(false);
});
