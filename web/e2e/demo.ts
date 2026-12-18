import { type ChildProcess, spawn } from "node:child_process";
import { mkdtemp } from "node:fs/promises";
import { createServer } from "node:net";
import { networkInterfaces, tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { test as base } from "@playwright/test";

export interface Demo {
  /** The address the launcher printed for opening the demo. */
  url: string;
  /** Addresses of this machine other than loopback, to show the demo is not reachable through them. */
  externalHosts: string[];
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

/** Resolves with the demo address once the launcher prints it, as an operator would read it. */
function printedAddress(child: ChildProcess): Promise<string> {
  return new Promise((done, fail) => {
    let output = "";
    const timer = setTimeout(() => fail(new Error(`make studio-demo did not print an address:\n${output}`)), 60_000);
    const read = (chunk: Buffer) => {
      output += chunk.toString();
      const found = output.match(/http:\/\/127\.0\.0\.1:\d+\/\S*demo\S*/i);
      if (found) {
        clearTimeout(timer);
        done(found[0].replace(/[\u001b\u009b][[()#;?]*(?:\d{1,4}(?:;\d{0,4})*)?[0-9A-ORZcf-nqry=><]/g, ""));
      }
    };
    child.stdout?.on("data", read);
    child.stderr?.on("data", read);
    child.once("exit", () => fail(new Error(`make studio-demo exited before printing an address:\n${output}`)));
  });
}

/** Launches the demo with the repository's own command, with an isolated home, no proxy and no studio backend running. */
export const test = base.extend<{ demo: Demo }>({
  demo: async ({}, use) => {
    const home = await mkdtemp(join(tmpdir(), "trellis-demo-"));
    const port = await freePort();
    const child = spawn("make", ["studio-demo"], {
      cwd: repositoryRoot,
      env: { PATH: process.env.PATH ?? "", HOME: home, STUDIO_DEMO_PORT: String(port), TERM: "dumb", NO_COLOR: "1", FORCE_COLOR: "0" },
      stdio: ["ignore", "pipe", "pipe"],
    });
    try {
      const printed = await printedAddress(child);
      const external = Object.values(networkInterfaces())
        .flatMap((addresses) => addresses ?? [])
        .filter((address) => address.family === "IPv4" && !address.internal)
        .map((address) => address.address);
      await use({ url: printed, externalHosts: external });
    } finally {
      if (child.exitCode === null) {
        const exited = new Promise((done) => child.once("exit", done));
        child.kill("SIGTERM");
        await exited;
      }
    }
  },
});

export { expect } from "@playwright/test";
