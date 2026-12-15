import { join } from "node:path";
import { expect, test } from "./studio";

test.use({ viewport: { width: 1440, height: 900 } });

const workflow = JSON.stringify({
  nodes: [
    { id: 4, type: "LoadImage", title: "Structure", inputs: [], outputs: [{ name: "IMAGE", type: "IMAGE", links: [1] }] },
    { id: 8, type: "SaveImage", inputs: [{ name: "images", type: "IMAGE", link: 1 }], outputs: [] },
  ],
  links: [[1, 4, 0, 8, 0, "IMAGE"]],
});

// A version saved from another page reaches this one through the real event stream, as an agent's draft does. The
// agent itself cannot run here, so the arrival path is exercised with the only other writer.
test("a version saved elsewhere appears in an open page without a reload, and leaves its displayed version and unsaved entries alone", async ({
  browser,
  page,
  studio,
}) => {
  await page.goto(studio.url);
  await page.getByRole("textbox", { name: "Project directory" }).fill(join(studio.scratch, "lighthouse"));
  await page.getByRole("button", { name: "Create project" }).click();
  const proposal = page.getByRole("region", { name: "Proposal" });
  await proposal.getByLabel("Workflow file").setInputFiles({ name: "workflow.json", mimeType: "application/json", buffer: Buffer.from(workflow) });
  await proposal.getByRole("button", { name: "Save version" }).click();
  const heading = proposal.getByRole("heading", { name: /^Version [0-9a-f]{7}$/ });
  await expect(heading).toBeVisible();
  const first = (await heading.innerText()).replace("Version ", "");
  await proposal.getByRole("textbox", { name: "Seeds" }).fill("11, 12");

  const other = await (await browser.newContext()).newPage();
  await other.goto(studio.url);
  const elsewhere = other.getByRole("region", { name: "Proposal" });
  await expect(elsewhere.getByRole("heading", { name: `Version ${first}` })).toBeVisible();
  await elsewhere.getByRole("textbox", { name: "Seeds" }).fill("3");
  await elsewhere.getByRole("button", { name: "Save version" }).click();
  await expect(elsewhere.getByRole("heading", { name: /^Version / })).not.toHaveText(`Version ${first}`);
  const second = (await elsewhere.getByRole("heading", { name: /^Version / }).innerText()).replace("Version ", "");

  const versions = proposal.getByRole("list", { name: "Versions" });
  await expect(versions.getByRole("button")).toHaveCount(2);
  await expect(versions.getByRole("button").first()).toHaveAccessibleName(new RegExp(`^Version ${second}`));
  await expect(proposal.getByRole("heading", { name: /^Version / })).toHaveText(`Version ${first}`);
  await expect(proposal.getByRole("textbox", { name: "Seeds" })).toHaveValue("11, 12");

  await versions.getByRole("button").first().click();
  await expect(proposal.getByRole("heading", { name: /^Version / })).toHaveText(`Version ${second}`);
});
