import { execFileSync } from "node:child_process";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { expect, test } from "./studio";

test.use({ viewport: { width: 1440, height: 900 } });

const gitEnvironment = { ...process.env, GIT_CONFIG_GLOBAL: "/dev/null", GIT_CONFIG_NOSYSTEM: "1" };

function git(directory: string, ...args: string[]): void {
  execFileSync("git", ["-C", directory, "-c", "user.name=t", "-c", "user.email=t@example.com", ...args], {
    env: gitEnvironment,
    stdio: "ignore",
  });
}

async function makeProject(directory: string): Promise<void> {
  await mkdir(directory, { recursive: true });
  git(directory, "init", "--initial-branch=main");
  await writeFile(join(directory, "trellis-project.json"), '{"format": 1}\n');
  git(directory, "add", "trellis-project.json");
  git(directory, "commit", "--message", "Create Trellis project");
}

test("the operator opens an existing project by typing its path and sees the empty workspace", async ({ page, studio }) => {
  const project = join(studio.scratch, "lighthouse");
  await makeProject(project);
  await page.goto(studio.url);

  await page.getByRole("tab", { name: "Open a project" }).click();
  const directory = page.getByRole("textbox", { name: "Project directory" });
  await expect(directory).toHaveValue(join(studio.home, "trellis-projects", "my-project"));
  await directory.fill(project);
  await page.getByRole("button", { name: "Open project" }).click();

  await expect(page.getByRole("navigation", { name: "Project sidebar" }).getByText("lighthouse")).toBeVisible();
  await expect(page.getByRole("main").getByText("Main · empty")).toBeVisible();
  await expect(page.getByRole("complementary", { name: "Conversation" }).getByText("No messages yet")).toBeVisible();
  await page.reload();
  await expect(page.getByRole("main").getByText("Main · empty")).toBeVisible();
});

test("directories that cannot be opened each say why, show no project and stay unchanged", async ({ page, studio }) => {
  const plain = join(studio.scratch, "plain");
  await mkdir(plain, { recursive: true });
  const bytes = Buffer.from([0, 1, 2, 255, 10]);
  await writeFile(join(plain, "notes.bin"), bytes);
  const missing = join(studio.scratch, "never-existed");
  await page.goto(studio.url);
  await page.getByRole("tab", { name: "Open a project" }).click();
  const directory = page.getByRole("textbox", { name: "Project directory" });
  const alert = page.getByRole("alert");

  await directory.fill(missing);
  await page.getByRole("button", { name: "Open project" }).click();
  await expect(alert).toContainText(missing);
  const missingMessage = await alert.innerText();

  await directory.fill(plain);
  await page.getByRole("button", { name: "Open project" }).click();
  await expect(alert).toContainText(plain);
  await expect(alert).not.toHaveText(missingMessage);

  await expect(page.getByText("Main · empty")).toHaveCount(0);
  expect(await readFile(join(plain, "notes.bin"))).toEqual(bytes);
});
