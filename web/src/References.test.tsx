import { render, screen, waitFor, within } from "@testing-library/react";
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
  expect(within(item).getByRole("combobox", { name: "Role of pose.png" })).toHaveValue("palette");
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
  expect(within(item).getByRole("combobox", { name: "Role of lighthouse.png" })).toHaveValue("unassigned");
});

// Slice #228, R7 change half: the list lets the operator change each role.

const withRole = { ...beforeRoles, id: "reference-2", purpose: "warm sunset tones", filename: "dusk.png", role: "palette" };

test("an unassigned reference is given a role from its list entry, and its purpose stays", async () => {
  const { studio, region, user } = await openWorkspace([beforeRoles]);
  const item = await within(region).findByRole("listitem");
  const role = within(item).getByRole("combobox", { name: "Role of lighthouse.png" });

  await user.selectOptions(role, "pose");

  await waitFor(() => expect(studio.references.storedRole("reference-1")).toBe("pose"));
  expect(studio.references.roleChanges).toEqual([{ id: "reference-1", role: "pose" }]);
  await waitFor(() => expect(item).not.toHaveTextContent(/unassigned/i));
  expect(role).toHaveValue("pose");
  expect(item).toHaveTextContent("structure");
});

test("each listed reference offers the seven assignable roles, and unassigned only while it has none", async () => {
  const { region } = await openWorkspace([beforeRoles, withRole]);
  const [unassigned, assigned] = await within(region).findAllByRole("listitem");

  const offered = (item: HTMLElement, name: string) =>
    within(within(item).getByRole("combobox", { name }))
      .getAllByRole("option")
      .filter((option) => !(option as HTMLOptionElement).disabled)
      .map((option) => (option as HTMLOptionElement).value);

  expect(offered(unassigned!, "Role of lighthouse.png")).toEqual(assignableRoles);
  expect(offered(assigned!, "Role of dusk.png")).toEqual(assignableRoles);
  expect(assigned).not.toHaveTextContent(/unassigned/i);
});

test("changing one reference's role leaves the other's alone", async () => {
  const { studio, region, user } = await openWorkspace([beforeRoles, withRole]);
  const [, assigned] = await within(region).findAllByRole("listitem");

  await user.selectOptions(within(assigned!).getByRole("combobox", { name: "Role of dusk.png" }), "texture");

  await waitFor(() => expect(studio.references.storedRole("reference-2")).toBe("texture"));
  expect(studio.references.storedRole("reference-1")).toBe("unassigned");
  expect(studio.references.roleChanges).toEqual([{ id: "reference-2", role: "texture" }]);
});

test("a role change the studio refuses is explained in words and the stored role still shows", async () => {
  const { studio, region, user } = await openWorkspace([withRole]);
  studio.references.refuseRoleChanges("A stored reference cannot be read.");
  const item = await within(region).findByRole("listitem");
  const role = within(item).getByRole("combobox", { name: "Role of dusk.png" });

  await user.selectOptions(role, "subject");

  expect(await within(region).findByRole("alert")).toHaveTextContent("A stored reference cannot be read.");
  await waitFor(() => expect(role).toHaveValue("palette"));
  expect(studio.references.storedRole("reference-2")).toBe("palette");
});
