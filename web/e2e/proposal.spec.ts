import { join } from "node:path";
import { type Page } from "@playwright/test";
import { expect, test } from "./studio";

test.use({ viewport: { width: 1440, height: 900 } });

const pixel = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==",
  "base64",
);

const workflow = JSON.stringify({
  nodes: [
    { id: 4, type: "LoadImage", title: "Structure", inputs: [], outputs: [{ name: "IMAGE", type: "IMAGE", links: [1] }] },
    { id: 8, type: "SaveImage", inputs: [{ name: "images", type: "IMAGE", link: 1 }], outputs: [] },
  ],
  links: [[1, 4, 0, 8, 0, "IMAGE"]],
});

async function createProject(page: Page, url: string, directory: string): Promise<void> {
  await page.goto(url);
  await page.getByRole("textbox", { name: "Project directory" }).fill(directory);
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("main").getByText("Main · empty")).toBeVisible();
}

test("two saved versions of a proposal are both present, with their content, after the studio restarts, and neither is ready without a node type source", async ({
  page,
  studio,
}) => {
  await createProject(page, studio.url, join(studio.scratch, "lighthouse"));
  const references = page.getByRole("region", { name: "References" });
  await references.getByLabel("Reference image").setInputFiles({ name: "pose.png", mimeType: "image/png", buffer: pixel });
  await references.getByRole("textbox", { name: "Purpose" }).fill("structure");
  await references.getByRole("button", { name: "Attach reference" }).click();
  await expect(references.getByRole("listitem").getByText("structure")).toBeVisible();
  const proposal = page.getByRole("region", { name: "Proposal" });

  await proposal.getByLabel("Workflow file").setInputFiles({ name: "workflow.json", mimeType: "application/json", buffer: Buffer.from(workflow) });
  await proposal.getByRole("button", { name: "Save version" }).click();
  await expect(proposal.getByRole("heading", { name: /^Version [0-9a-f]{7}$/ })).toBeVisible();
  const first = (await proposal.getByRole("heading", { name: /^Version / }).innerText()).replace("Version ", "");

  await proposal.getByRole("combobox", { name: "Reference for Structure" }).selectOption({ label: "structure (pose.png)" });
  await proposal.getByRole("textbox", { name: "Seeds" }).fill("11");
  await proposal.getByRole("spinbutton", { name: "Output count" }).fill("1");
  await proposal.getByRole("button", { name: "Save version" }).click();
  await expect(proposal.getByRole("status")).toContainText("Saved version");
  await expect(proposal.getByRole("heading", { name: /^Version / })).not.toHaveText(`Version ${first}`);
  const second = (await proposal.getByRole("heading", { name: /^Version / }).innerText()).replace("Version ", "");
  expect(second).not.toBe(first);

  await studio.restart();
  await page.goto(studio.url);

  const reopened = page.getByRole("region", { name: "Proposal" });
  await expect(reopened.getByRole("heading", { name: `Version ${second}` })).toBeVisible();
  await expect(reopened.getByRole("region", { name: "Readiness" }).getByText("Not ready")).toBeVisible();
  await expect(reopened.getByRole("region", { name: "What this version will run" }).getByText("1 render")).toBeVisible();
  await expect(reopened.getByRole("list", { name: "Versions" }).getByRole("button")).toHaveCount(2);
  await reopened.getByRole("list", { name: "Versions" }).getByRole("button", { name: new RegExp(`^Version ${first}`) }).click();
  await expect(reopened.getByRole("heading", { name: `Version ${first}` })).toBeVisible();
  await expect(reopened.getByRole("region", { name: "What this version will run" }).getByText("No references bound")).toBeVisible();
});
