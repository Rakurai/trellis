import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { fakeStudio } from "./fakeStudio";

const earlier = {
  id: "reference-1",
  purpose: "the keeper's cottage, only the roofline",
  filename: "cottage.png",
  media_type: "image/png",
  size_bytes: 4,
  added_at: "2026-12-14T12:00:00Z",
};

async function openWorkspace(references: NonNullable<NonNullable<Parameters<typeof fakeStudio>[0]>["references"]> = []) {
  window.history.replaceState(null, "", "/integration");
  const studio = fakeStudio({ project: { name: "lighthouse", path: "/projects/lighthouse" }, references });
  render(<App api={studio.api} events={studio.events.open} />);
  const region = await screen.findByRole("region", { name: "References" });
  return { studio, region, user: userEvent.setup() };
}

const image = () => new File(["png"], "pose.png", { type: "image/png" });

test("a reference the studio refuses is explained in words and is not listed", async () => {
  const { region, user } = await openWorkspace();

  await user.upload(within(region).getByLabelText("Reference image"), image());
  await user.click(within(region).getByRole("button", { name: "Attach reference" }));

  expect(await within(region).findByRole("alert")).toHaveTextContent("A reference needs an image and a purpose.");
  expect(within(region).queryByRole("listitem")).toBeNull();
});

test("a reference is attached with its image and the purpose as typed, and listed with both", async () => {
  const purpose = "Warm sunset tones, but keep the horizon cool & quiet.";
  const { studio, region, user } = await openWorkspace();

  await user.upload(within(region).getByLabelText("Reference image"), image());
  await user.type(within(region).getByRole("textbox", { name: "Purpose" }), purpose);
  await user.click(within(region).getByRole("button", { name: "Attach reference" }));

  const item = await within(region).findByRole("listitem");
  expect(item).toHaveTextContent(purpose);
  expect(within(item).getByRole("img", { name: "pose.png" })).toBeInTheDocument();
  expect(studio.references.attachments).toEqual([{ fields: ["file", "purpose"], purpose }]);
  expect(within(region).queryByRole("combobox")).toBeNull();
  await waitFor(() => expect(within(region).getByRole("textbox", { name: "Purpose" })).toHaveValue(""));
});

test("a reference stored earlier lists with its original purpose and file name and offers nothing to assign", async () => {
  const { region } = await openWorkspace([earlier]);

  const item = await within(region).findByRole("listitem");

  expect(item).toHaveTextContent(earlier.purpose);
  expect(within(item).getByRole("img", { name: "cottage.png" })).toBeInTheDocument();
  expect(within(item).queryByRole("combobox")).toBeNull();
});
