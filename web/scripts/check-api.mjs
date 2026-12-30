// Regenerates the OpenAPI document and the TypeScript types into a scratch directory
// and fails when either differs from the committed file.
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const web = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const scratch = mkdtempSync(join(tmpdir(), "check-api-"));

function run(command, args, cwd) {
  const result = spawnSync(command, args, { cwd, stdio: "inherit" });
  if (result.status !== 0) {
    rmSync(scratch, { recursive: true, force: true });
    process.exit(result.status ?? 1);
  }
}

const openapi = join(scratch, "openapi.json");
const schema = join(scratch, "schema.d.ts");
run(".venv/bin/python", [ "-m", "trellis_studio.openapi", "--output", openapi], join(web, ".."));
run("node_modules/.bin/openapi-typescript", [ openapi, "-o", schema], web);

const stale = [
  ["openapi.json", openapi],
  ["src/api/schema.d.ts", schema],
].filter(([committed, fresh]) => readFileSync(join(web, committed), "utf8") !== readFileSync(fresh, "utf8"));
rmSync(scratch, { recursive: true, force: true });

if (stale.length > 0) {
  console.error(`Out of date: ${stale.map(([name]) => name).join(", ")}. Run npm run openapi && npm run generate:api.`);
  process.exit(1);
}
console.log("API document and types are current.");
