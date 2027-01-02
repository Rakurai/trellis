import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { ImportDialog } from "./ImportDialog";
import { StudioFailure, studioQueries, type Tab } from "./studio";

const tab = { id: "a" } as Tab;

function setup() {
  const act = vi.fn().mockResolvedValue(undefined);
  const onClose = vi.fn();
  render(
    <QueryClientProvider client={studioQueries()}>
      <ImportDialog project="/p" target="kite on main" tab={tab} act={act} onClose={onClose} />
    </QueryClientProvider>,
  );
  return { act, onClose, user: userEvent.setup() };
}

const night = (version: string, extra: string[] = []) =>
  Response.json({
    path: "/flows",
    parent: null,
    entries: [
      { name: "night.json", path: "/flows/night.json", directory: false, version },
      ...extra.map((name) => ({ name, path: `/flows/${name}`, directory: false, version: "x" })),
    ],
  });

afterEach(() => vi.unstubAllGlobals());

it("prepares a browsed workflow with its version and a typed path without one", async () => {
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => night("v3")));
  const { act, onClose, user } = setup();

  await user.click(screen.getByRole("button", { name: "Browse workflows" }));
  await user.click(await screen.findByRole("button", { name: "night.json" }));
  await user.click(screen.getByRole("button", { name: "Prepare draft" }));
  expect(act).toHaveBeenLastCalledWith("prepare", { tab: "a", path: "/flows/night.json", version: "v3" });
  expect(onClose).toHaveBeenCalled();

  await user.clear(screen.getByLabelText("Workflow path"));
  await user.type(screen.getByLabelText("Workflow path"), "/flows/night.json ");
  await user.click(screen.getByRole("button", { name: "Prepare draft" }));
  expect(act).toHaveBeenLastCalledWith("prepare", { tab: "a", path: "/flows/night.json" });
});

it("keeps the dialog open and shows the refusal when the workflow cannot be prepared", async () => {
  const { act, onClose, user } = setup();
  act.mockRejectedValueOnce(new Error("Workflow is not valid JSON"));

  await user.type(screen.getByLabelText("Workflow path"), "/x.json");
  await user.click(screen.getByRole("button", { name: "Prepare draft" }));

  expect(await screen.findByText("Workflow is not valid JSON")).toBeInTheDocument();
  expect(onClose).not.toHaveBeenCalled();
});

it("refreshes the listing after a stale-version refusal and prepares only the file chosen again", async () => {
  let listed = 0;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => (listed++ === 0 ? night("v1") : night("v2", ["dusk.json"]))));
  const { act, onClose, user } = setup();
  act.mockRejectedValueOnce(new StudioFailure([{field:"workflow.version",message:"Source updated"}]));

  await user.click(screen.getByRole("button", { name: "Browse workflows" }));
  await user.click(await screen.findByRole("button", { name: "night.json" }));
  await user.click(screen.getByRole("button", { name: "Prepare draft" }));

  expect(await screen.findByRole("button", { name: "dusk.json" })).toBeInTheDocument();
  expect(onClose).not.toHaveBeenCalled();
  expect(screen.getByLabelText("Workflow path")).toHaveValue("");
  expect(screen.getByRole("button", { name: "Prepare draft" })).toBeDisabled();

  await user.click(screen.getByRole("button", { name: "night.json" }));
  await user.click(screen.getByRole("button", { name: "Prepare draft" }));

  expect(act).toHaveBeenLastCalledWith("prepare", { tab: "a", path: "/flows/night.json", version: "v2" });
  expect(onClose).toHaveBeenCalled();
});
