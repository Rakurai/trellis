import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { fakeStudio } from "./fakeStudio";

async function openWorkspace() {
  window.history.replaceState(null, "", "/integration");
  const studio = fakeStudio({ project: { name: "lighthouse", path: "/projects/lighthouse" } });
  render(<App api={studio.api} events={studio.events.open} />);
  return screen.findByRole("region", { name: "Trusted values" });
}

test("the form that registers a trusted value says the handle is public and what the guarantee does not cover", async () => {
  const region = await openWorkspace();

  expect(within(region).getByLabelText("Handle name")).toBeInTheDocument();
  expect(within(region).getByLabelText("Value")).toHaveAttribute("type", "password");
  expect(within(region).getByRole("button", { name: "Register value" })).toBeInTheDocument();
  expect(region).toHaveTextContent(/handle is public/i);
  expect(region).toHaveTextContent(/pasted .* before .* not protected/i);
  expect(region).toHaveTextContent(/common value .* block .* messages/i);
});

test("registering sends the value once, clears the field, and lists the handle without the value", async () => {
  window.history.replaceState(null, "", "/integration");
  const studio = fakeStudio({ project: { name: "lighthouse", path: "/projects/lighthouse" } });
  render(<App api={studio.api} events={studio.events.open} />);
  const region = await screen.findByRole("region", { name: "Trusted values" });
  const user = userEvent.setup();

  await user.type(within(region).getByLabelText("Handle name"), "api_key");
  await user.type(within(region).getByLabelText("Value"), "s3cret-value");
  await user.click(within(region).getByRole("button", { name: "Register value" }));

  expect(await within(region).findByText("Registered")).toBeInTheDocument();
  expect(studio.trusted.sent).toEqual([{ handle: "api_key", value: "s3cret-value" }]);
  expect(within(region).getByLabelText("Value")).toHaveValue("");
  expect(region).not.toHaveTextContent("s3cret-value");
  expect(JSON.stringify({ ...window.localStorage })).not.toContain("s3cret-value");
});

test("the value field is cleared when the studio refuses the entry, and the refusal is explained", async () => {
  const studio = fakeStudio({ project: { name: "lighthouse", path: "/projects/lighthouse" } });
  window.history.replaceState(null, "", "/integration");
  render(<App api={studio.api} events={studio.events.open} />);
  const region = await screen.findByRole("region", { name: "Trusted values" });
  const user = userEvent.setup();

  await user.type(within(region).getByLabelText("Handle name"), "1 bad name");
  await user.type(within(region).getByLabelText("Value"), "s3cret-value");
  await user.click(within(region).getByRole("button", { name: "Register value" }));

  expect(await within(region).findByRole("alert")).toHaveTextContent(/A handle is letters, digits and underscores/);
  expect(within(region).getByLabelText("Value")).toHaveValue("");
  expect(within(region).queryByRole("listitem")).toBeNull();
});

test("replacing reuses the form for that handle and the list still shows one entry", async () => {
  const studio = fakeStudio({
    project: { name: "lighthouse", path: "/projects/lighthouse" },
    trusted: { handles: [{ handle: "api_key" }] },
  });
  window.history.replaceState(null, "", "/integration");
  render(<App api={studio.api} events={studio.events.open} />);
  const region = await screen.findByRole("region", { name: "Trusted values" });
  const user = userEvent.setup();

  await user.click(await within(region).findByRole("button", { name: "Replace api_key" }));
  expect(within(region).getByLabelText("Handle name")).toHaveValue("api_key");
  await user.type(within(region).getByLabelText("Value"), "new-value");
  await user.click(within(region).getByRole("button", { name: "Register value" }));

  expect(await within(region).findByText("Replaced api_key.")).toBeInTheDocument();
  expect(studio.trusted.sent).toEqual([{ handle: "api_key", value: "new-value" }]);
  expect(within(region).getAllByRole("listitem")).toHaveLength(1);
});

test("deleting names the handle it deletes, and an unresolved handle is explained", async () => {
  const studio = fakeStudio({
    project: { name: "lighthouse", path: "/projects/lighthouse" },
    trusted: { handles: [{ handle: "api_key" }, { handle: "old_token", state: "unresolved" }] },
  });
  window.history.replaceState(null, "", "/integration");
  render(<App api={studio.api} events={studio.events.open} />);
  const region = await screen.findByRole("region", { name: "Trusted values" });
  const user = userEvent.setup();

  expect(await within(region).findByText(/Unresolved: the credential store no longer holds its value/)).toBeInTheDocument();
  await user.click(within(region).getByRole("button", { name: "Delete old_token" }));

  expect(await within(region).findByText("Deleted old_token.")).toBeInTheDocument();
  const items = within(region).getAllByRole("listitem");
  expect(items).toHaveLength(1);
  expect(items[0]).toHaveTextContent("api_key");
});

test("a machine without a credential store says so and the form cannot be used", async () => {
  const studio = fakeStudio({
    project: { name: "lighthouse", path: "/projects/lighthouse" },
    trusted: { storeAvailable: false },
  });
  window.history.replaceState(null, "", "/integration");
  render(<App api={studio.api} events={studio.events.open} />);
  const region = await screen.findByRole("region", { name: "Trusted values" });

  expect(await within(region).findByText(/unavailable on this machine/i)).toBeInTheDocument();
  expect(within(region).getByRole("button", { name: "Register value" })).toBeDisabled();
  expect(within(region).getByLabelText("Value")).toBeDisabled();
});
