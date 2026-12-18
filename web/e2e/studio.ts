import { type ChildProcess, execFileSync, spawn } from "node:child_process";
import { chmodSync, mkdirSync, writeFileSync } from "node:fs";
import { mkdir, mkdtemp } from "node:fs/promises";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { delimiter, dirname, join, resolve } from "node:path";
import { test as base } from "@playwright/test";

export interface Studio {
  url: string;
  home: string;
  /** A fresh directory path that does not exist yet. */
  scratch: string;
  /** Stops the studio process and starts another on the same address and home. */
  restart(): Promise<void>;
  /** Builds the recorded-comparison scenario of `tests/recorded_support.py` at `<scratch>/<name>`. */
  recorded(name: string, options?: RecordedOptions): Recorded;
  /** Appends exp-007 to a built scenario's run, as the producer does while a viewer is open. */
  advance(recorded: Recorded): Advanced;
  /** A Git clone of a built scenario with its records, and its media only when asked. */
  clone(recorded: Recorded, name: string, options?: { withMedia?: boolean }): ClonedProject;
}

export interface RecordedOptions {
  /** Outputs of exp-001: one (default), two replicas, or six of which one file is missing and one digest is wrong. */
  slots?: "single" | "two" | "damaged";
  /** Gives the abandoned record exp-006 a retained picture. */
  abandonedMedia?: boolean;
  /** Whether the baseline's `evidence_ref` names its attempt directory (default) or the picture inside it. */
  baselineEvidence?: "directory" | "file";
  /** Commits Trellis's project marker, so the project is a Studio project and not an external target. */
  marked?: boolean;
}

export interface RecordedSlot {
  replica: number;
  node: string;
  index: number;
  kind: "good" | "missing-file" | "wrong-digest";
  /** The picture the slot's record should show, whether or not it can. */
  image: Buffer;
}

/** What a spec expects of a built scenario, as `tests/recorded_support.py build` prints it. */
export interface Recorded {
  path: string;
  /** The first run's id and its branch. */
  run: string;
  branch: string;
  /** `baseline` and `exp-001` … `exp-006` to the commit that records each. */
  commits: Record<string, string>;
  /** The expected picture of each record with one retained picture, by experiment id. */
  images: Record<string, Buffer>;
  /** The earlier attempt of exp-003 that its record does not name. */
  staleImage: Buffer;
  baselineImage: Buffer;
  /** The outputs of exp-001 when the scenario lays out several. */
  slots: RecordedSlot[];
  /** A later run: no baseline, one experiment `exp-001` with no measured parent, and its own picture. */
  later: { run: string; branch: string; commit: string; image: Buffer };
}

export interface Advanced {
  experiment: string;
  commit: string;
  image: Buffer;
}

export interface ClonedProject {
  path: string;
  /** The first run's branch as the clone knows it. */
  branch: string;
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

interface RecordedJson {
  path: string;
  run: string;
  branch: string;
  commits: Record<string, string>;
  images: Record<string, string>;
  stale_image: string;
  baseline_image: string;
  slots: { replica: number; node: string; index: number; kind: RecordedSlot["kind"]; image: string }[];
  later: { run: string; branch: string; commit: string; image: string };
}

/** Runs a command of `tests/recorded_support.py` with the studio's own environment and returns the JSON it prints. */
function scenario(env: Record<string, string | undefined>, ...command: string[]): unknown {
  const script = join(repositoryRoot, "tests", "recorded_support.py");
  return JSON.parse(execFileSync("uv", ["run", "--project", repositoryRoot, "python", script, ...command], { env, encoding: "utf8" }));
}

/** Starts a real studio process (the built frontend served by the real backend) with an isolated home. */
export const test = base.extend<{ studio: Studio }>({
  studio: async ({}, use) => {
    const root = await mkdtemp(join(tmpdir(), "trellis-e2e-"));
    const home = join(root, "home");
    const port = await freePort();
    const url = `http://127.0.0.1:${port}`;
    // `clo` first on the studio's PATH is the stand-in for the installed read commands (`tests/fake_clo.py`), so the real
    // read path runs against the scenario's recorded answers and never against anything a developer has installed.
    const shims = join(root, "bin");
    const python = execFileSync("uv", ["run", "--project", repositoryRoot, "python", "-c", "import sys; print(sys.executable)"], { encoding: "utf8" }).trim();
    const env = {
      ...process.env,
      HOME: home,
      GIT_CONFIG_GLOBAL: join(root, "no-such-gitconfig"),
      GIT_CONFIG_NOSYSTEM: "1",
      PATH: `${shims}${delimiter}${process.env.PATH ?? ""}`,
    };
    await mkdir(home);
    mkdirSync(shims);
    writeFileSync(join(shims, "clo"), `#!/bin/sh\nexec "${python}" "${join(repositoryRoot, "tests", "fake_clo.py")}" "$@"\n`);
    chmodSync(join(shims, "clo"), 0o755);
    const scratch = join(root, "scratch");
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
        scratch,
        restart: async () => {
          await stop();
          await start();
        },
        recorded: (name, options = {}) => {
          const flags = [
            ...(options.slots ? ["--slots", options.slots] : []),
            ...(options.abandonedMedia ? ["--abandoned-media"] : []),
            ...(options.baselineEvidence ? ["--baseline-evidence", options.baselineEvidence] : []),
            ...(options.marked ? ["--marked"] : []),
          ];
          const printed = scenario(env, "build", join(scratch, name), ...flags) as RecordedJson;
          const picture = (encoded: string) => Buffer.from(encoded, "base64");
          return {
            path: printed.path,
            run: printed.run,
            branch: printed.branch,
            commits: printed.commits,
            images: Object.fromEntries(Object.entries(printed.images).map(([experiment, encoded]) => [experiment, picture(encoded)])),
            staleImage: picture(printed.stale_image),
            baselineImage: picture(printed.baseline_image),
            slots: printed.slots.map((slot) => ({ ...slot, image: picture(slot.image) })),
            later: { ...printed.later, image: picture(printed.later.image) },
          };
        },
        advance: (recorded) => {
          const printed = scenario(env, "advance", recorded.path) as { experiment: string; commit: string; image: string };
          return { ...printed, image: Buffer.from(printed.image, "base64") };
        },
        clone: (recorded, name, options = {}) =>
          scenario(env, "clone", recorded.path, join(scratch, name), ...(options.withMedia ? ["--with-media"] : [])) as ClonedProject,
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
 * `neighbor` adds a second, scored output whose retained file is absent. The record keeps no output digest, as one written
 * before digests were kept.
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
  const image = options.retainImage ? Buffer.from(options.imageBytes ?? PIXEL_PNG) : null;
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
