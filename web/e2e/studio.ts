import { type ChildProcess, execFileSync, spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdirSync, writeFileSync } from "node:fs";
import { mkdir, mkdtemp } from "node:fs/promises";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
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

/** A small valid PNG literal (the same fixture as references.spec.ts), so the browser decodes a real picture. */
export const PIXEL_PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==",
  "base64",
);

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
 * A disposable Trellis project made with plain Git and nothing else: an approved proposal version with an
 * aesthetic score axis, and a finished attempt whose evaluator kept the picture but scored nothing, with the engine's
 * recorded `required.hat` check unverified. The files are the ones the studio itself writes; no engine, model or render runs. `retainImage: false`
 * removes the retained picture afterwards, as a cleared cache would. `imageBytes` replaces the retained picture's bytes.
 * `neighbor` adds a second, scored output whose retained file is absent and which keeps no digest. The first output's record
 * keeps the digest of the original picture, as the studio writes it, so a file replaced afterwards is not the record's.
 */
export function seedUnverifiedResult(
  project: string,
  options: { retainImage: boolean; imageBytes?: Buffer; neighbor?: boolean },
): SeededResult {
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
          id: "aesthetic",
          label: "Aesthetic",
          kind: "score_axis",
          measure: "aesthetic",
        },
      ],
    },
    budget: { seeds: options.neighbor ? [1234, 1235] : [1234], output_count: options.neighbor ? 2 : 1 },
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
  const original = Buffer.from(options.imageBytes ?? PIXEL_PNG);
  const image = options.retainImage ? original : null;
  put(
    join(directory, "attempt.json"),
    JSON.stringify({
      format: 1,
      attempt_id: attemptId,
      branch: "integration",
      run_config_version: version,
      seeds: options.neighbor ? [1234, 1235] : [1234],
      output_count: options.neighbor ? 2 : 1,
      bindings: [{ slot: "style_ref", reference: REFERENCE, purpose: "structure" }],
      engine: { run_id: "run-1", run_directory: join(project, ".git", "no-engine-run"), process_id: 1, process_started_at: "2026-12-01T10:00:00+00:00" },
      state: "complete",
      created_at: "2026-12-01T10:00:00+00:00",
      result: {
        evaluation_version: "ev-1",
        outputs: [
          {
            slot_id: "output-1",
            index: 1,
            status: "evaluation_failed_with_image",
            scores: null,
            sha256: createHash("sha256").update(original).digest("hex"),
            checks: [{ name: "required.hat", status: "unverified", reason: null }],
          },
          ...(options.neighbor ? [{ slot_id: "output-2", index: 2, status: "scored", scores: { aesthetic: 0.9 } }] : []),
        ],
        aggregates: null,
        checks: { "required.hat": { status: "unverified", passed: 0, failed: 0, unverified: 1 } },
      },
      conversation_position: { kind: "empty" },
    }),
  );
  if (image) put(join(directory, "outputs", "output-1.png"), image);
  return { project, attemptId, image };
}
