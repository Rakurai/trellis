import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { fakeStudio } from "./fakeStudio";

async function openWorkspace() {
  window.history.replaceState(null, "", "/integration");
  render(<App api={fakeStudio({ project: { name: "lighthouse", path: "/projects/lighthouse" } }).api} />);
  await screen.findByRole("navigation", { name: "Project sidebar" });
  await within(screen.getByRole("complementary", { name: "Conversation" })).findByText("No messages yet");
}

const sidebar = () => screen.getByRole("navigation", { name: "Project sidebar" });
const conversation = () => screen.getByRole("complementary", { name: "Conversation" });

test("both panels start expanded with a labelled toggle that reports its state", async () => {
  await openWorkspace();

  expect(within(sidebar()).getByRole("button", { name: "Collapse sidebar" })).toHaveAttribute("aria-expanded", "true");
  expect(within(conversation()).getByRole("button", { name: "Hide conversation" })).toHaveAttribute(
    "aria-expanded",
    "true",
  );
  expect(within(sidebar()).getByRole("link", { name: "Integration" })).toBeVisible();
  expect(within(conversation()).getByText("No messages yet")).toBeVisible();
});

test("the sidebar collapses to its toggle and expands again, leaving the conversation alone", async () => {
  await openWorkspace();
  const user = userEvent.setup();

  await user.click(within(sidebar()).getByRole("button", { name: "Collapse sidebar" }));

  expect(within(sidebar()).queryByRole("link", { name: "Integration" })).toBeNull();
  expect(within(sidebar()).getByRole("button", { name: "Expand sidebar" })).toHaveAttribute("aria-expanded", "false");
  expect(within(conversation()).getByText("No messages yet")).toBeVisible();
  expect(within(screen.getByRole("main")).getByText("Main · empty")).toBeVisible();

  await user.click(within(sidebar()).getByRole("button", { name: "Expand sidebar" }));

  expect(within(sidebar()).getByRole("link", { name: "Integration" })).toBeVisible();
  expect(within(sidebar()).getByText("lighthouse")).toBeVisible();
});

test("the conversation hides to its toggle and shows again, leaving the sidebar alone", async () => {
  await openWorkspace();
  const user = userEvent.setup();

  await user.click(within(conversation()).getByRole("button", { name: "Hide conversation" }));

  expect(within(conversation()).queryByText("No messages yet")).toBeNull();
  expect(within(conversation()).getByRole("button", { name: "Show conversation" })).toHaveAttribute(
    "aria-expanded",
    "false",
  );
  expect(within(sidebar()).getByRole("link", { name: "Integration" })).toBeVisible();
  expect(within(screen.getByRole("main")).getByText("Main · empty")).toBeVisible();

  await user.click(within(conversation()).getByRole("button", { name: "Show conversation" }));

  expect(within(conversation()).getByText("No messages yet")).toBeVisible();
});

test("with both panels collapsed the status stays readable in words", async () => {
  await openWorkspace();
  const user = userEvent.setup();

  await user.click(within(sidebar()).getByRole("button", { name: "Collapse sidebar" }));
  await user.click(within(conversation()).getByRole("button", { name: "Hide conversation" }));

  expect(within(screen.getByRole("main")).getByText("Main · empty")).toBeVisible();
  expect(within(screen.getByRole("main")).getByRole("heading", { name: "lighthouse" })).toBeVisible();
});
