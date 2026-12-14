import { type ChildProcess, spawn } from "node:child_process";
import { mkdir, mkdtemp } from "node:fs/promises";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { test as base } from "@playwright/test";

export interface Studio {
  url: string;
  home: string;
  /** A fresh directory path that does not exist yet. */
  scratch: string;
  /** Stops the studio process and starts another on the same address and home, given a project path or none. */
  restart(project?: string): Promise<void>;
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

/** Starts a real studio process (the built frontend served by the real backend) with an isolated home. */
export const test = base.extend<{ studio: Studio }>({
  studio: async ({}, use) => {
    const root = await mkdtemp(join(tmpdir(), "trellis-e2e-"));
    const home = join(root, "home");
    const port = await freePort();
    const url = `http://127.0.0.1:${port}`;
    const env = {
      ...process.env,
      HOME: home,
      GIT_CONFIG_GLOBAL: join(root, "no-such-gitconfig"),
      GIT_CONFIG_NOSYSTEM: "1",
    };
    await mkdir(home);
    let child: ChildProcess | null = null;

    async function stop(): Promise<void> {
      const running = child;
      if (!running || running.exitCode !== null) return;
      const exited = new Promise((done) => running.once("exit", done));
      running.kill("SIGTERM");
      await exited;
    }

    async function start(project?: string): Promise<void> {
      const arguments_ = ["run", "--project", repositoryRoot, "trellis-studio", ...(project ? [project] : []), "--port", String(port)];
      child = spawn("uv", arguments_, { env, stdio: "ignore" });
      await waitUntilServing(url, child);
    }

    try {
      await start();
      await use({
        url,
        home,
        scratch: join(root, "scratch"),
        restart: async (project) => {
          await stop();
          await start(project);
        },
      });
    } finally {
      await stop();
    }
  },
});

export { expect } from "@playwright/test";
