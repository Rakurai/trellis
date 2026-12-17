import { type ChildProcess, execFileSync, spawn } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import { mkdir, mkdtemp } from "node:fs/promises";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { deflateSync } from "node:zlib";
import { test as base } from "@playwright/test";

export interface Studio {
  url: string;
  home: string;
  /** A fresh directory path that does not exist yet. */
  scratch: string;
  /** Stops the studio process and starts another on the same address and home. */
  restart(): Promise<void>;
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

    async function start(): Promise<void> {
      const arguments_ = ["run", "--project", repositoryRoot, "trellis-studio", "--port", String(port)];
      child = spawn("uv", arguments_, { env, stdio: "ignore" });
      await waitUntilServing(url, child);
    }

    try {
      await start();
      await use({
        url,
        home,
        scratch: join(root, "scratch"),
        restart: async () => {
          await stop();
          await start();
        },
      });
    } finally {
      await stop();
    }
  },
});

export { expect } from "@playwright/test";

const crcTable = Array.from({ length: 256 }, (_, n) => {
  let c = n;
  for (let bit = 0; bit < 8; bit++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c >>> 0;
});

function crc32(bytes: Buffer): number {
  let c = 0xffffffff;
  for (const byte of bytes) c = crcTable[(c ^ byte) & 0xff]! ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function pngChunk(kind: string, data: Buffer): Buffer {
  const body = Buffer.concat([Buffer.from(kind, "ascii"), data]);
  const length = Buffer.alloc(4);
  length.writeUInt32BE(data.length);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(body));
  return Buffer.concat([length, body, crc]);
}

/** A genuine RGB PNG of diagonal stripes, so the browser decodes a real picture. */
export function stripedPng(side = 64): Buffer {
  const rows: Buffer[] = [];
  for (let y = 0; y < side; y++) {
    const row = Buffer.alloc(1 + side * 3);
    for (let x = 0; x < side; x++) {
      const stripe = (x + y) % 16 < 8;
      row.set(stripe ? [200, 90, 40] : [30, 60, 140], 1 + x * 3);
    }
    rows.push(row);
  }
  const header = Buffer.alloc(13);
  header.writeUInt32BE(side, 0);
  header.writeUInt32BE(side, 4);
  header.set([8, 2, 0, 0, 0], 8);
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    pngChunk("IHDR", header),
    pngChunk("IDAT", deflateSync(Buffer.concat(rows))),
    pngChunk("IEND", Buffer.alloc(0)),
  ]);
}

function git(directory: string, input: Buffer | null, ...args: string[]): string {
  const identity = ["-c", "user.name=Trellis test", "-c", "user.email=test@example.invalid"];
  const output = execFileSync("git", [...identity, ...args], {
    cwd: directory,
    env: { ...process.env, GIT_CONFIG_GLOBAL: "/dev/null", GIT_CONFIG_NOSYSTEM: "1" },
    ...(input ? { input } : {}),
  });
  return output.toString("utf8").trim();
}

function put(path: string, content: string | Buffer): void {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, content);
}

/** Exactly as the studio's tests lay a workflow out: its bytes are what Main publishes. */
const WORKFLOW = '{"nodes":[{"id":1,"type":"LoadImage","title":"style_ref"},{"id":2,"type":"SaveImage"}],"links":[]}\n';
const REFERENCE = "ab".repeat(16);

export interface SeededResult {
  /** The disposable Trellis project's directory. */
  project: string;
  attemptId: string;
  /** The picture the attempt retained for Output 1, or null when it was removed. */
  image: Buffer | null;
}

/**
 * A disposable Trellis project made with plain Git and nothing else: an approved proposal version holding a required
 * aesthetic check, and a finished attempt whose evaluator kept the picture but scored nothing, so that check is
 * unverified. The files are the ones the studio itself writes; no engine, model or render runs. `retainImage: false`
 * removes the retained picture afterwards, as a cleared cache would.
 */
export function seedUnverifiedResult(project: string, options: { retainImage: boolean }): SeededResult {
  mkdirSync(project, { recursive: true });
  git(project, null, "init", "-b", "main");
  put(join(project, "trellis-project.json"), '{"format": 1}\n');
  git(project, null, "add", "trellis-project.json");
  git(project, null, "commit", "-m", "Create Trellis project");

  const config = {
    format: 1,
    workflow: { path: "workflows/baseline.json" },
    bindings: [{ reference_id: REFERENCE, purpose: "structure", slot: "style_ref" }],
    intended_change: { kind: "baseline_only" },
    evaluation: {
      version: "ev-1",
      checks: [
        {
          id: "aesthetic-floor",
          label: "Aesthetic floor",
          kind: "required",
          scope: "per_output",
          measure: "aesthetic",
          threshold: { kind: "score", direction: "at_least", value: 0.7 },
          evidence: "axis_score",
        },
      ],
    },
    budget: { seeds: [1234], output_count: 1 },
  };
  const configBlob = git(project, Buffer.from(JSON.stringify(config)), "hash-object", "-w", "--stdin");
  const workflowBlob = git(project, Buffer.from(WORKFLOW), "hash-object", "-w", "--no-filters", "--stdin");
  const workflows = git(project, Buffer.from(`100644 blob ${workflowBlob}\tbaseline.json\n`), "mktree");
  const entries = `100644 blob ${configBlob}\trun-config.json\n040000 tree ${workflows}\tworkflows\n`;
  const tree = git(project, Buffer.from(entries), "mktree");
  const version = git(project, null, "commit-tree", tree, "-m", "Save proposal version");
  git(project, null, "update-ref", "refs/trellis/proposal/integration", version);

  const attemptId = "5e1ec7ed0000000000000000000000a1";
  const directory = join(project, ".git", "trellis-studio", "attempts", attemptId);
  const image = options.retainImage ? stripedPng() : null;
  put(
    join(directory, "attempt.json"),
    JSON.stringify({
      format: 1,
      attempt_id: attemptId,
      branch: "integration",
      run_config_version: version,
      seeds: [1234],
      output_count: 1,
      bindings: [{ slot: "style_ref", reference: REFERENCE, purpose: "structure" }],
      engine: { run_id: "run-1", run_directory: join(project, ".git", "no-engine-run"), process_id: 1, process_started_at: "2026-12-01T10:00:00+00:00" },
      state: "complete",
      created_at: "2026-12-01T10:00:00+00:00",
      result: {
        evaluation_version: "ev-1",
        outputs: [{ slot_id: "output-1", index: 1, status: "evaluation_failed_with_image", scores: null }],
        aggregates: null,
      },
      conversation_position: { kind: "empty" },
    }),
  );
  if (image) put(join(directory, "outputs", "output-1.png"), image);
  return { project, attemptId, image };
}
