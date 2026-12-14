import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { fakeStudio } from "./fakeStudio";

const lighthouse = { name: "lighthouse", path: "/projects/lighthouse" };

function visit(path: string) {
  window.history.replaceState(null, "", path);
}

test("the root address redirects to the stored location and shows that view", async () => {
  visit("/");
  const studio = fakeStudio({ project: lighthouse });
  render(<App api={studio.api} />);

  expect(await within(await screen.findByRole("main")).findByText("Main · empty")).toBeVisible();
  await waitFor(() => expect(window.location.pathname).toBe("/integration"));
});

test("a location's own address shows the same view, with the sidebar entry marked as current", async () => {
  visit("/integration");
  const studio = fakeStudio({ project: lighthouse });
  render(<App api={studio.api} />);

  const sidebar = await screen.findByRole("navigation", { name: "Project sidebar" });
  const entry = within(sidebar).getByRole("link", { name: "Integration" });
  expect(entry).toHaveAttribute("href", "/integration");
  expect(entry).toHaveAttribute("aria-current", "page");
  expect(within(screen.getByRole("main")).getByText("Main · empty")).toBeVisible();
  await waitFor(() => expect(studio.viewed).toContain("integration"));
});

test.each(["/nowhere", "/integration/extra"])(
  "the address %s names no location, so the operator is told in words and no empty view is shown",
  async (address) => {
    visit(address);
    const studio = fakeStudio({ project: lighthouse });
    render(<App api={studio.api} />);

    const main = await screen.findByRole("main");
    expect(await within(main).findByText(/no location/i)).toBeVisible();
    expect(within(main).getByRole("link", { name: "Integration" })).toHaveAttribute("href", "/integration");
    expect(within(main).queryByText("Main · empty")).not.toBeInTheDocument();
    expect(window.location.pathname).toBe(address);
  },
);

test("a project that failed to open is reported in the studio's words with both choices still available", async () => {
  visit("/");
  const message = "/projects/gone does not exist. Check the path, or choose a different directory.";
  const studio = fakeStudio({ openFailure: { kind: "directory_missing", message } });
  render(<App api={studio.api} />);

  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  expect(screen.getByRole("tab", { name: "Create a project" })).toBeVisible();
  expect(screen.getByRole("tab", { name: "Open a project" })).toBeVisible();
  expect(screen.queryByRole("navigation", { name: "Project sidebar" })).not.toBeInTheDocument();
  expect(screen.queryByText("Main · empty")).not.toBeInTheDocument();
});

test("a location's address with no project open shows the first screen, never an empty workspace", async () => {
  visit("/integration");
  render(<App api={fakeStudio().api} />);

  expect(await screen.findByRole("tab", { name: "Open a project" })).toBeVisible();
  expect(screen.queryByRole("navigation", { name: "Project sidebar" })).not.toBeInTheDocument();
  expect(screen.queryByText("Main · empty")).not.toBeInTheDocument();
});

test("opening a project after a failure clears the report and lands on the project's location", async () => {
  visit("/");
  const message = "/projects/gone does not exist. Check the path, or choose a different directory.";
  render(<App api={fakeStudio({ openFailure: { kind: "directory_missing", message } }).api} />);
  const user = userEvent.setup();

  await user.click(await screen.findByRole("tab", { name: "Open a project" }));
  const directory = screen.getByRole("textbox", { name: "Project directory" });
  await user.clear(directory);
  await user.type(directory, "/projects/lighthouse");
  await user.click(screen.getByRole("button", { name: "Open project" }));

  expect(await within(await screen.findByRole("main")).findByText("Main · empty")).toBeVisible();
  expect(screen.queryByText(message)).not.toBeInTheDocument();
  await waitFor(() => expect(window.location.pathname).toBe("/integration"));
});
