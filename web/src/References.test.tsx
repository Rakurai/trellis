import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { fakeStudio } from "./fakeStudio";

const stored = {
  id: "reference-1",
  purpose: "palette",
  filename: "dusk.png",
  media_type: "image/png",
  size_bytes: 4,
  added_at: "2026-12-14T12:00:00Z",
};

async function openWorkspace(references = [] as (typeof stored)[]) {
  window.history.replaceState(null, "", "/integration");
  const studio = fakeStudio({ project: { name: "lighthouse", path: "/projects/lighthouse" }, references });
  render(<App api={studio.api} events={studio.events.open} />);
  const region = await screen.findByRole("region", { name: "References" });
  return { studio, region };
}

test("an attached image with its purpose appears in the workspace as a reference", async () => {
  const { region } = await openWorkspace();
  const user = userEvent.setup();

  await user.upload(within(region).getByLabelText("Reference image"), new File(["png"], "pose.png", { type: "image/png" }));
  await user.type(within(region).getByRole("textbox", { name: "Purpose" }), "structure");
  await user.click(within(region).getByRole("button", { name: "Attach reference" }));

  const item = await within(region).findByRole("listitem");
  expect(within(item).getByText("structure")).toBeVisible();
  expect(within(item).getByRole("img", { name: "pose.png" })).toBeVisible();
  expect(within(region).getByRole("textbox", { name: "Purpose" })).toHaveValue("");
});

test("references the studio already stores are listed when the project opens", async () => {
  const { region } = await openWorkspace([stored]);

  const item = await within(region).findByRole("listitem");
  expect(within(item).getByText("palette")).toBeVisible();
  expect(within(item).getByRole("img", { name: "dusk.png" })).toBeVisible();
});

test("a reference the studio refuses is explained in words and is not listed", async () => {
  const { region } = await openWorkspace();
  const user = userEvent.setup();

  await user.upload(within(region).getByLabelText("Reference image"), new File(["png"], "pose.png", { type: "image/png" }));
  await user.click(within(region).getByRole("button", { name: "Attach reference" }));

  expect(await within(region).findByRole("alert")).toHaveTextContent("A reference needs an image and a purpose.");
  expect(within(region).queryByRole("listitem")).toBeNull();
});
