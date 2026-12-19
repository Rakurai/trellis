import { type ChildProcess, execFileSync, spawn } from "node:child_process";
import { chmodSync, mkdirSync, writeFileSync } from "node:fs";
import { mkdir, mkdtemp } from "node:fs/promises";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { delimiter, join, resolve } from "node:path";
import { test as base } from "@playwright/test";

export interface Studio {
  url: string;
  home: string;
  /** A fresh directory path that does not exist yet. */
  scratch: string;
  /** The directory the fake `clo` reads its `script.json` from and writes its `calls.jsonl` and `holding` to. */
  fakeClo: string;
}

const repositoryRoot = resolve(import.meta.dirname, "..", "..");

async function freePort(): Promise<number> {
  return new Promise((done, fail) => {
    const probe = createServer();
    probe.once("error", fail);
    probe.listen(0, "127.0.0.1", () => {
      const address = probe.address();
      const port = typeof address === "object" && address ? address.port : 0;
      probe.close(() => done(port));
    });
  });
}

async function waitUntilServing(url: string, process: ChildProcess): Promise<void> {
  const deadline = Date.now() + 30_000;
  for (;;) {
    if (process.exitCode !== null) throw new Error("studio exited before serving");
    try {
      if ((await fetch(`${url}/api/studio`)).ok) return;
    } catch {
      // not listening yet
    }
    if (Date.now() > deadline) throw new Error("studio did not start in time");
    await new Promise((wait) => setTimeout(wait, 100));
  }
}

/**
 * Starts the built frontend on the real backend with an isolated home, a scripted Studio Agent and the fake `clo` and
 * `comfy-opt` of `tests/fake_clo.py` first on the search path, so nothing a developer has installed runs.
 */
export const test = base.extend<{ studio: Studio }>({
  studio: async ({}, use) => {
    const root = await mkdtemp(join(tmpdir(), "trellis-e2e-"));
    const home = join(root, "home");
    const port = await freePort();
    const url = `http://127.0.0.1:${port}`;
    const shims = join(root, "bin");
    const fakeClo = join(root, "fake-clo");
    const python = execFileSync("uv", ["run", "--project", repositoryRoot, "python", "-c", "import sys; print(sys.executable)"], { encoding: "utf8" }).trim();
    const { ANTHROPIC_API_KEY: _key, ...inherited } = process.env;
    const env = {
      ...inherited,
      HOME: home,
      FAKE_CLO_DIR: fakeClo,
      GIT_CONFIG_GLOBAL: join(root, "no-such-gitconfig"),
      GIT_CONFIG_NOSYSTEM: "1",
      PATH: `${shims}${delimiter}${process.env.PATH ?? ""}`,
    };
    await mkdir(home);
    mkdirSync(shims);
    mkdirSync(fakeClo);
    for (const program of ["clo", "comfy-opt"]) {
      writeFileSync(join(shims, program), `#!/bin/sh\nexec "${python}" "${join(repositoryRoot, "tests", "fake_clo.py")}" ${program} "$@"\n`);
      chmodSync(join(shims, program), 0o755);
    }
    const child = spawn("uv", ["run", "--project", repositoryRoot, "python", join(repositoryRoot, "web", "e2e", "serve_studio.py"), "--port", String(port)], { env, stdio: "ignore" });
    try {
      await waitUntilServing(url, child);
      await use({ url, home, scratch: join(root, "scratch"), fakeClo });
    } finally {
      const exited = new Promise((done) => child.once("exit", done));
      child.kill("SIGTERM");
      await exited;
    }
  },
});

export { expect } from "@playwright/test";
