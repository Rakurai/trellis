import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { fakeStudio } from "./fakeStudio";

const assignableRoles = ["subject", "structure", "pose", "palette", "style", "texture", "other"];

const beforeRoles = {
  id: "reference-1",
  purpose: "structure",
  filename: "lighthouse.png",
  media_type: "image/png",
  size_bytes: 4,
  added_at: "2026-12-14T12:00:00Z",
};

async function openWorkspace(references: (typeof beforeRoles)[] = []) {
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

test("the attach form offers the seven assignable roles as a required choice, and not unassigned", async () => {
  const { region } = await openWorkspace();

  const role = within(region).getByRole("combobox", { name: "Role" });

  expect(role).toBeRequired();
  const offered = within(role)
    .getAllByRole("option")
    .map((option) => (option as HTMLOptionElement).value)
    .filter((value) => value !== "");
  expect(offered).toEqual(assignableRoles);
  expect(role).toHaveValue("");
});

test("a reference attached with a role is listed with that role beside its purpose", async () => {
  const { region, user } = await openWorkspace();

  await user.upload(within(region).getByLabelText("Reference image"), image());
  await user.type(within(region).getByRole("textbox", { name: "Purpose" }), "warm sunset tones");
  await user.selectOptions(within(region).getByRole("combobox", { name: "Role" }), "palette");
  await user.click(within(region).getByRole("button", { name: "Attach reference" }));

  const item = await within(region).findByRole("listitem");
  expect(item).toHaveTextContent("warm sunset tones");
  expect(item).toHaveTextContent(/palette/i);
  expect(item).not.toHaveTextContent(/unassigned/i);
});

test("attaching without choosing a role lists nothing", async () => {
  const { region, user } = await openWorkspace();

  await user.upload(within(region).getByLabelText("Reference image"), image());
  await user.type(within(region).getByRole("textbox", { name: "Purpose" }), "warm sunset tones");
  await user.click(within(region).getByRole("button", { name: "Attach reference" }));

  expect(within(region).queryByRole("listitem")).toBeNull();
});

test("a reference stored before roles existed is visibly marked unassigned", async () => {
  const { region } = await openWorkspace([beforeRoles]);

  const item = await within(region).findByRole("listitem");

  expect(item).toHaveTextContent("structure");
  expect(item).toHaveTextContent(/unassigned/i);
});
