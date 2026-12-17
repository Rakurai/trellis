import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { type FakeEntry, fakeStudio } from "./fakeStudio";

const failure = {
  kind: "runtime_unavailable",
  what_failed: "The Studio Agent could not be reached, so it could not reply.",
  what_still_works: "Your project, references and earlier conversation are unaffected.",
};

async function openThread(entries: FakeEntry[] = []) {
  window.history.replaceState(null, "", "/integration");
  const studio = fakeStudio({ project: { name: "lighthouse", path: "/projects/lighthouse" }, entries });
  render(<App api={studio.api} events={studio.events.open} />);
  const conversation = await screen.findByRole("complementary", { name: "Conversation" });
  await within(conversation).findByRole("textbox", { name: "Message" });
  return { studio, conversation };
}

async function send(conversation: HTMLElement, text: string) {
  const user = userEvent.setup();
  await user.type(within(conversation).getByRole("textbox", { name: "Message" }), text);
  await user.click(within(conversation).getByRole("button", { name: "Send" }));
  return user;
}

test("a sent message appears, the composer clears and the reply streams in as it grows", async () => {
  const { studio, conversation } = await openThread();

  await send(conversation, "Draw a lighthouse");

  expect(await within(conversation).findByText("Draw a lighthouse")).toBeVisible();
  expect(within(conversation).getByRole("textbox", { name: "Message" })).toHaveValue("");
  await act(async () => studio.thread.stream("Hel"));
  expect(await within(conversation).findByText("Hel")).toBeVisible();
  await act(async () => studio.thread.stream("lo"));
  expect(await within(conversation).findByText("Hello")).toBeVisible();
  await act(async () => studio.thread.end("completed"));
  await waitFor(() => expect(within(conversation).queryByRole("button", { name: "Stop reply" })).toBeNull());
  expect(within(conversation).getByText("Hello")).toBeVisible();
});

test("a message is sent and shown exactly as written, whatever it contains", async () => {
  const text = "Use the key sk-test-1234 and $STUDIO_TOKEN in the prompt, as written.";
  const { conversation } = await openThread();

  await send(conversation, text);

  expect(await within(conversation).findByText(text)).toBeVisible();
  expect(within(conversation).queryByRole("alert")).toBeNull();
});

test("new streamed text leaves the draft being typed untouched", async () => {
  const { studio, conversation } = await openThread();
  await send(conversation, "Draw a lighthouse");
  await within(conversation).findByText("Draw a lighthouse");
  const user = userEvent.setup();
  await user.type(within(conversation).getByRole("textbox", { name: "Message" }), "a half-written next ques");

  await act(async () => studio.thread.stream("Hel"));
  await within(conversation).findByText("Hel");

  expect(within(conversation).getByRole("textbox", { name: "Message" })).toHaveValue("a half-written next ques");
});

test("Stop reply is offered only while a reply streams, keeps the partial text and shows the reply as stopped", async () => {
  const { studio, conversation } = await openThread();
  expect(within(conversation).queryByRole("button", { name: "Stop reply" })).toBeNull();
  await send(conversation, "Draw a lighthouse");
  await act(async () => studio.thread.stream("Hel"));
  await within(conversation).findByText("Hel");
  const user = userEvent.setup();

  await user.click(within(conversation).getByRole("button", { name: "Stop reply" }));
  await waitFor(() => expect(studio.thread.stops).toEqual(["reply-1"]));
  await act(async () => studio.thread.end("stopped"));

  expect(await within(conversation).findByText("Stopped")).toBeVisible();
  expect(within(conversation).getByText("Hel")).toBeVisible();
  expect(within(conversation).queryByRole("button", { name: "Stop reply" })).toBeNull();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(within(conversation).getByRole("button", { name: "Send" })).toBeEnabled();
});

test("a failed reply says what failed and what still works, and the conversation stays usable", async () => {
  const { studio, conversation } = await openThread();
  await send(conversation, "Draw a lighthouse");
  await act(async () => studio.thread.end("failed", failure));

  expect(await within(conversation).findByText(failure.what_failed)).toBeVisible();
  expect(within(conversation).getByText(failure.what_still_works)).toBeVisible();
  expect(within(conversation).getByRole("textbox", { name: "Message" })).toBeEnabled();
  expect(within(conversation).queryByRole("button", { name: "Stop reply" })).toBeNull();
});

test("a reopened thread shows its stored turns, with an interrupted reply marked incomplete, and starts nothing", async () => {
  const { studio, conversation } = await openThread([
    { kind: "operator", id: "message-1", text: "Draw a lighthouse", subject: { kind: "integration" } },
    { kind: "agent", id: "reply-1", message_id: "message-1", text: "Hel", state: "partial", failure: null },
  ]);

  expect(within(conversation).getByText("Draw a lighthouse")).toBeVisible();
  expect(within(conversation).getByText("Hel")).toBeVisible();
  expect(within(conversation).getByText("Incomplete")).toBeVisible();
  expect(within(conversation).queryByText("No messages yet")).toBeNull();
  expect(within(conversation).queryByRole("button", { name: "Stop reply" })).toBeNull();
  expect(studio.thread.stops).toEqual([]);
});

test("after the event stream drops and returns, the thread shows the stored state, not what the stream last said", async () => {
  const { studio, conversation } = await openThread();
  await send(conversation, "Draw a lighthouse");
  await act(async () => studio.thread.stream("Hel"));
  await within(conversation).findByText("Hel");

  studio.events.drop();
  act(() => studio.thread.endQuietly("completed", "lo world"));
  expect(within(conversation).queryByText("Hello world")).toBeNull();
  act(() => studio.events.reconnect(studio.thread.revision));

  expect(await within(conversation).findByText("Hello world")).toBeVisible();
  expect(within(conversation).queryByRole("button", { name: "Stop reply" })).toBeNull();
});
