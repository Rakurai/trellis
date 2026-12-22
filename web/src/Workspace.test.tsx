import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderStudio, workspaceRoutes } from "./testSupport";

/** The smallest element holding both a panel's title and its collapse control: the title bar. It must hold none of the panel's content. */
function titleBar(title: HTMLElement, toggle: HTMLElement) {
  let bar: HTMLElement | null = title;
  while (bar && !bar.contains(toggle)) bar = bar.parentElement;
  return bar as HTMLElement;
}

test("each panel's collapse control sits in its title bar, before its content", async () => {
  renderStudio(workspaceRoutes());
  const sidebar = await screen.findByRole("navigation", { name: "Project sidebar" });
  const conversation = screen.getByRole("complementary", { name: "Conversation" });

  const sidebarToggle = within(sidebar).getByRole("button", { name: "Collapse sidebar" });
  const sidebarBar = titleBar(within(sidebar).getByText("lighthouse"), sidebarToggle);
  expect(sidebarBar).not.toBe(sidebar);
  expect(within(sidebarBar).queryAllByRole("link")).toEqual([]);

  const conversationToggle = within(conversation).getByRole("button", { name: "Hide conversation" });
  const conversationBar = titleBar(within(conversation).getByRole("heading", { name: "Main" }), conversationToggle);
  expect(conversationBar).not.toBe(conversation);
  expect(within(conversationBar).queryByRole("textbox", { name: "Message" })).toBeNull();
  expect(conversationToggle.compareDocumentPosition(within(conversation).getByRole("textbox", { name: "Message" })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

test("the collapse controls still hide and restore their panels", async () => {
  renderStudio(workspaceRoutes());
  const conversation = await screen.findByRole("complementary", { name: "Conversation" });
  await userEvent.click(within(conversation).getByRole("button", { name: "Hide conversation" }));
  expect(within(conversation).queryByRole("textbox", { name: "Message" })).toBeNull();
  await userEvent.click(within(conversation).getByRole("button", { name: "Show conversation" }));
  expect(within(conversation).getByRole("textbox", { name: "Message" })).toBeVisible();

  const sidebar = screen.getByRole("navigation", { name: "Project sidebar" });
  await userEvent.click(within(sidebar).getByRole("button", { name: "Collapse sidebar" }));
  expect(within(sidebar).queryAllByRole("link")).toEqual([]);
  await userEvent.click(within(sidebar).getByRole("button", { name: "Expand sidebar" }));
  expect(within(sidebar).getAllByRole("link").length).toBeGreaterThan(0);
});
