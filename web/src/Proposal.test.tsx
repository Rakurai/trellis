import { Profiler } from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { type FakeVersionSeed, sampleWorkflow } from "./fakeProposal";
import { fakeStudio } from "./fakeStudio";

const reference = {
  id: "reference-1",
  purpose: "palette",
  filename: "dusk.png",
  media_type: "image/png",
  size_bytes: 4,
  added_at: "2026-12-14T12:00:00Z",
};

const promptCheck = {
  id: "prompt-adherence",
  label: "Follows the prompt",
  kind: "required",
  scope: "per_output",
  measure: "prompt_adherence",
  threshold: { kind: "score", value: 0.7, direction: "at_least" },
  evidence: "axis_score",
};

const unevidencedCheck = {
  id: "no-watermark",
  label: "Has no watermark",
  kind: "required",
  scope: "per_output",
  measure: "watermark",
  threshold: { kind: "detection", holds_when: "absent" },
  evidence: null,
};

const styleTarget = {
  id: "style-median",
  label: "Median style match",
  kind: "optional_target",
  scope: "aggregate",
  measure: "style_match",
  threshold: { kind: "score", value: 0.6, direction: "at_least" },
  evidence: "axis_score",
};

const bound = { reference_id: "reference-1", slot: "Structure" };

async function openProposal(proposal: FakeVersionSeed[] = []) {
  window.history.replaceState(null, "", "/integration");
  const studio = fakeStudio({
    project: { name: "lighthouse", path: "/projects/lighthouse" },
    references: [reference],
    proposal,
  });
  render(<App api={studio.api} events={studio.events.open} />);
  const region = await screen.findByRole("region", { name: "Proposal" });
  return { studio, region, user: userEvent.setup() };
}

const summary = (region: HTMLElement) => within(region).getByRole("region", { name: "What this version will run" });
const readiness = (region: HTMLElement) => within(region).getByRole("region", { name: "Readiness" });
const versionButtons = (region: HTMLElement) => within(within(region).getByRole("list", { name: "Versions" })).getAllByRole("button");

async function supply(region: HTMLElement, user: ReturnType<typeof userEvent.setup>, text: string) {
  await user.upload(within(region).getByLabelText("Workflow file"), new File([text], "workflow.json", { type: "application/json" }));
  await user.click(within(region).getByRole("button", { name: "Save version" }));
}

test("supplying a UI-format workflow creates the first version, shown with its identifier and image inputs", async () => {
  const { region, user } = await openProposal();
  expect(within(region).getByText(/No proposal yet/)).toBeVisible();

  await supply(region, user, sampleWorkflow);

  expect(await within(region).findByRole("status")).toHaveTextContent("Saved version 1111111");
  expect(within(region).getByRole("heading", { name: "Version 1111111" })).toBeVisible();
  expect(within(region).getByRole("combobox", { name: "Reference for Structure" })).toBeVisible();
  expect(versionButtons(region)).toHaveLength(1);
});

test("a workflow that is not UI format is refused in words and no version appears", async () => {
  const { region, user } = await openProposal();

  await supply(region, user, "this is not json");

  expect(await within(region).findByRole("alert")).toHaveTextContent("That file is not a UI-format ComfyUI workflow.");
  expect(within(region).queryByRole("list", { name: "Versions" })).toBeNull();
  expect(within(region).getByText(/No proposal yet/)).toBeVisible();
});

test("binding a reference shows its own purpose, and saving adds a version while the earlier one stays reviewable", async () => {
  const { region, user } = await openProposal([{ readiness: { kind: "incomplete", problems: [] } }]);
  await within(region).findByRole("heading", { name: "Version 1111111" });
  expect(within(summary(region)).getByText("No references bound")).toBeVisible();

  await user.selectOptions(within(region).getByRole("combobox", { name: "Reference for Structure" }), "palette (dusk.png)");
  await user.click(within(region).getByRole("button", { name: "Save version" }));

  expect(await within(region).findByRole("heading", { name: "Version 2222222" })).toBeVisible();
  const item = within(summary(region)).getByRole("listitem", { name: "Structure" });
  expect(within(item).getByText("palette")).toBeVisible();
  expect(versionButtons(region)).toHaveLength(2);
  await user.click(versionButtons(region)[1]!);
  expect(await within(region).findByRole("heading", { name: "Version 1111111" })).toBeVisible();
  expect(within(summary(region)).getByText("No references bound")).toBeVisible();
});

test("saving with nothing changed says so and adds no version", async () => {
  const { region, user } = await openProposal([{ seeds: [1], output_count: 1 }]);
  await within(region).findByRole("heading", { name: "Version 1111111" });

  await user.click(within(region).getByRole("button", { name: "Save version" }));

  expect(await within(region).findByRole("status")).toHaveTextContent("No change. This is still version 1111111.");
  expect(versionButtons(region)).toHaveLength(1);
});

test("the summary states the references, the change, the checks and targets and the number of renders in plain terms", async () => {
  const { region } = await openProposal([
    {
      bindings: [bound],
      checks: [promptCheck, unevidencedCheck, styleTarget],
      seeds: [11, 12],
      output_count: 2,
      constraints: ["no text in the image"],
    },
  ]);
  await within(region).findByRole("heading", { name: "Version 1111111" });
  const plain = summary(region);

  expect(within(within(plain).getByRole("listitem", { name: "Structure" })).getByText("palette")).toBeVisible();
  expect(within(plain).getByText("Baseline only")).toBeVisible();
  const required = within(within(plain).getByRole("list", { name: "Checks every output must pass" })).getAllByRole("listitem");
  expect(required).toHaveLength(2);
  expect(required[0]).toHaveTextContent("Follows the prompt");
  expect(required[0]).toHaveTextContent("Measures prompt_adherence");
  expect(required[0]).toHaveTextContent("Judged on each output");
  expect(required[0]).toHaveTextContent("Threshold: at least 0.7");
  expect(required[0]).toHaveTextContent("Evidence: per-axis score");
  expect(required[1]).toHaveTextContent("Evidence: unverified");
  const targets = within(within(plain).getByRole("list", { name: "Optional targets" })).getAllByRole("listitem");
  expect(targets).toHaveLength(1);
  expect(targets[0]).toHaveTextContent("Median style match");
  expect(targets[0]).toHaveTextContent("Judged on the set of outputs");
  expect(within(plain).getByText("2 renders")).toBeVisible();
  expect(within(plain).getByText("no text in the image")).toBeVisible();
  expect(plain.textContent).not.toMatch(/[$€£]|minute|second|hour/i);
});

test("an incomplete version names what is missing and is never shown as ready, while a complete one is", async () => {
  const { region, user } = await openProposal([
    { readiness: { kind: "ready" } },
    {
      readiness: {
        kind: "incomplete",
        problems: [
          { code: "slot_unbound", subject: "Structure", message: "Image input Structure has no reference bound." },
          { code: "no_required_check", subject: "evaluation", message: "No check is required." },
        ],
      },
    },
  ]);
  await within(region).findByRole("heading", { name: "Version 2222222" });

  expect(within(readiness(region)).getByText("Not ready")).toBeVisible();
  expect(within(readiness(region)).getByText("Image input Structure has no reference bound.")).toBeVisible();
  expect(within(readiness(region)).getByText("No check is required.")).toBeVisible();
  expect(within(readiness(region)).queryByText("Ready")).toBeNull();
  expect(versionButtons(region).map((button) => button.textContent)).toEqual([
    expect.stringContaining("Version 2222222"),
    expect.stringContaining("Version 1111111"),
  ]);
  expect(versionButtons(region)[0]).toHaveAccessibleName(/Not ready/);
  expect(versionButtons(region)[1]).toHaveAccessibleName(/Ready/);

  await user.click(versionButtons(region)[1]!);

  expect(await within(region).findByRole("heading", { name: "Version 1111111" })).toBeVisible();
  expect(within(readiness(region)).getByText("Ready")).toBeVisible();
});

test("a stored version that cannot be read is shown as unreadable in words and never as ready", async () => {
  const { region } = await openProposal([{ unreadable: true }]);

  await within(region).findByRole("heading", { name: "Version 1111111" });

  expect(within(readiness(region)).getByText("Unreadable")).toBeVisible();
  expect(within(readiness(region)).getByText("This version's run config cannot be read.")).toBeVisible();
  expect(within(readiness(region)).queryByText("Ready")).toBeNull();
  expect(versionButtons(region)[0]).toHaveAccessibleName(/Unreadable/);
});

test("graph and evaluation detail open on demand and show the version being displayed", async () => {
  const { region, user } = await openProposal([
    { checks: [promptCheck], seeds: [1], output_count: 1 },
    { checks: [promptCheck, styleTarget], seeds: [1], output_count: 1 },
  ]);
  await within(region).findByRole("heading", { name: "Version 2222222" });
  const graph = within(region).getByRole("button", { name: "Workflow graph" });
  const evaluation = within(region).getByRole("button", { name: "Evaluation detail" });
  expect(graph).toHaveAttribute("aria-expanded", "false");
  expect(within(region).queryByText("LoadImage")).toBeNull();

  await user.click(graph);
  await user.click(evaluation);

  expect(graph).toHaveAttribute("aria-expanded", "true");
  const graphDetail = within(region).getByRole("region", { name: "Workflow graph" });
  expect(within(graphDetail).getByText("From version 2222222")).toBeVisible();
  expect(within(graphDetail).getByText("LoadImage")).toBeVisible();
  expect(within(graphDetail).getByText("SaveImage")).toBeVisible();
  const evaluationDetail = within(region).getByRole("region", { name: "Evaluation detail" });
  expect(within(evaluationDetail).getByText("From version 2222222")).toBeVisible();
  expect(within(evaluationDetail).getByText("style_match")).toBeVisible();

  await user.click(versionButtons(region)[1]!);

  await within(region).findByRole("heading", { name: "Version 1111111" });
  expect(within(within(region).getByRole("region", { name: "Evaluation detail" })).getByText("From version 1111111")).toBeVisible();
  expect(within(within(region).getByRole("region", { name: "Evaluation detail" })).queryByText("style_match")).toBeNull();
});

test("editing the checks, seeds and output count saves a new version that shows them", async () => {
  const { region, user } = await openProposal([{ bindings: [bound], seeds: [1], output_count: 1 }]);
  await within(region).findByRole("heading", { name: "Version 1111111" });

  await user.click(within(region).getByRole("button", { name: "Add check" }));
  const check = within(region).getByRole("group", { name: "Check 1" });
  await user.type(within(check).getByRole("textbox", { name: "Label" }), "Looks sharp");
  await user.selectOptions(within(check).getByRole("combobox", { name: "Kind" }), "Required");
  await user.selectOptions(within(check).getByRole("combobox", { name: "Scope" }), "Each output");
  await user.type(within(check).getByRole("textbox", { name: "Measure" }), "sharpness");
  await user.selectOptions(within(check).getByRole("combobox", { name: "Threshold type" }), "Score");
  await user.type(within(check).getByRole("spinbutton", { name: "Threshold value" }), "0.8");
  await user.selectOptions(within(check).getByRole("combobox", { name: "Direction" }), "At least");
  await user.selectOptions(within(check).getByRole("combobox", { name: "Evidence" }), "Per-axis score");
  const seeds = within(region).getByRole("textbox", { name: "Seeds" });
  await user.clear(seeds);
  await user.type(seeds, "7, 8, 9");
  const outputs = within(region).getByRole("spinbutton", { name: "Output count" });
  await user.clear(outputs);
  await user.type(outputs, "3");
  await user.click(within(region).getByRole("button", { name: "Save version" }));

  expect(await within(region).findByRole("heading", { name: "Version 2222222" })).toBeVisible();
  const required = within(within(summary(region)).getByRole("list", { name: "Checks every output must pass" }));
  expect(required.getByText("Looks sharp")).toBeVisible();
  expect(within(summary(region)).getByText("3 renders")).toBeVisible();
  expect(within(region).getByRole("textbox", { name: "Seeds" })).toHaveValue("7, 8, 9");
});

test("seeds that are not whole numbers are refused in words and nothing is saved", async () => {
  const { region, user } = await openProposal([{ seeds: [1], output_count: 1 }]);
  await within(region).findByRole("heading", { name: "Version 1111111" });
  const seeds = within(region).getByRole("textbox", { name: "Seeds" });

  await user.clear(seeds);
  await user.type(seeds, "one, two");
  await user.click(within(region).getByRole("button", { name: "Save version" }));

  expect(await within(region).findByRole("alert")).toHaveTextContent("Seeds must be whole numbers separated by commas.");
  expect(versionButtons(region)).toHaveLength(1);
});

test("the result of a save never shows while an earlier version is still displayed", async () => {
  window.history.replaceState(null, "", "/integration");
  const studio = fakeStudio({
    project: { name: "lighthouse", path: "/projects/lighthouse" },
    references: [reference],
  });
  // A slow list refetch after the save, as on a real network, opens the gap between the save result and the selection.
  const get = studio.api.GET.bind(studio.api);
  studio.api.GET = ((path: string, ...rest: unknown[]) =>
    path === "/api/project/proposal/versions"
      ? new Promise((resolve) => setTimeout(resolve, 150)).then(() => (get as (...a: unknown[]) => unknown)(path, ...rest))
      : (get as (...a: unknown[]) => unknown)(path, ...rest)) as typeof studio.api.GET;
  const post = studio.api.POST.bind(studio.api);
  studio.api.POST = ((...args: unknown[]) =>
    new Promise((resolve) => setTimeout(resolve, 150)).then(() => (post as (...a: unknown[]) => unknown)(...args))) as typeof studio.api.POST;
  const contradictions: string[] = [];
  const checkEachCommit = () => {
    const status = document.querySelector('[role="status"]')?.textContent ?? "";
    const heading = [...document.querySelectorAll("h3")].find((node) => node.textContent?.startsWith("Version "))?.textContent ?? "";
    if (status.includes("Saved version 2222222") && heading !== "Version 2222222") contradictions.push(`${status} | ${heading}`);
  };
  render(
    <Profiler id="studio" onRender={checkEachCommit}>
      <App api={studio.api} events={studio.events.open} />
    </Profiler>,
  );
  const region = await screen.findByRole("region", { name: "Proposal" });
  const user = userEvent.setup();
  await within(region).findByLabelText("Workflow file");
  await supply(region, user, sampleWorkflow);
  await within(region).findByRole("heading", { name: "Version 1111111" });
  await within(region).findByRole("status");

  await user.type(within(region).getByRole("textbox", { name: "Seeds" }), "2");
  await user.click(within(region).getByRole("button", { name: "Save version" }));
  expect(within(region).queryByRole("status")).toBeNull();
  expect(await within(region).findByRole("heading", { name: "Version 2222222" })).toBeVisible();
  expect(await within(region).findByRole("status")).toHaveTextContent("Saved version 2222222");

  expect(contradictions).toEqual([]);
});
