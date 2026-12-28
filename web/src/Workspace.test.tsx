import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderStudio, workspaceRoutes } from "./testSupport";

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
