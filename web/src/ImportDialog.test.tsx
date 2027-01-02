import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { ImportDialog } from "./ImportDialog";
import { studioQueries, type Tab } from "./studio";

const tab = { id: "a" } as Tab;

function setup() {
  const act = vi.fn().mockResolvedValue(undefined);
  const onClose = vi.fn();
  render(
    <QueryClientProvider client={studioQueries()}>
      <ImportDialog project="/p" tab={tab} act={act} onClose={onClose} />
    </QueryClientProvider>,
  );
  return { act, onClose, user: userEvent.setup() };
}

afterEach(() => vi.unstubAllGlobals());

it("prepares a browsed workflow with its version and a typed path without one", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(async () =>
      Response.json({
        path: "/flows",
        parent: null,
        entries: [{ name: "night.json", path: "/flows/night.json", directory: false, version: "v3" }],
      }),
    ),
  );
  const { act, onClose, user } = setup();

  expect(screen.getByRole("button", { name: "Prepare import" })).toBeDisabled();
  await user.click(screen.getByRole("button", { name: "Browse workflows" }));
  await user.click(await screen.findByRole("button", { name: "night.json" }));
  await user.click(screen.getByRole("button", { name: "Prepare import" }));
  expect(act).toHaveBeenLastCalledWith("prepare", { tab: "a", path: "/flows/night.json", version: "v3" });
  expect(onClose).toHaveBeenCalled();

  await user.clear(screen.getByLabelText("Workflow path"));
  await user.type(screen.getByLabelText("Workflow path"), "/flows/night.json ");
  await user.click(screen.getByRole("button", { name: "Prepare import" }));
  expect(act).toHaveBeenLastCalledWith("prepare", { tab: "a", path: "/flows/night.json" });
});

it("keeps the dialog open and shows the refusal when the workflow cannot be prepared", async () => {
  const { act, onClose, user } = setup();
  act.mockRejectedValueOnce(new Error("Workflow changed since it was listed"));

  await user.type(screen.getByLabelText("Workflow path"), "/x.json");
  await user.click(screen.getByRole("button", { name: "Prepare import" }));

  expect(await screen.findByText("Workflow changed since it was listed")).toBeInTheDocument();
  expect(onClose).not.toHaveBeenCalled();
});
