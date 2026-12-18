import type { components } from "./api/schema";

/** The studio's proposal routes, faked at the network boundary for component tests. Responses are typed against the generated schema so the fake cannot drift from the routes. */

type Schemas = components["schemas"];
type FakeReadiness = Schemas["VersionView"]["readiness"];

/** The body of a save request, as the studio takes it. `workflow` null keeps the previous version's workflow. */
type FakeSave = Schemas["SaveRequest"];

/** A version the studio already stores. `readiness` states what the studio reports for it. Checks are written loosely in tests and checked against the schema where the fake stores them. */
export interface FakeVersionSeed extends Partial<Omit<FakeSave, "checks">> {
  checks?: Record<string, unknown>[];
  /** Who made the version. A version the operator saved is the default. */
  source?: Source;
  readiness?: FakeReadiness;
}

interface FakeReferenceLike {
  id: string;
  purpose: string;
}

type StoredVersion = Schemas["VersionView"] & { workflow: string };
type Source = Schemas["VersionView"]["source"];

/** A UI-format workflow with one titled image input, "Structure", feeding one saved output. */
export const sampleWorkflow = JSON.stringify({
  nodes: [
    { id: 4, type: "LoadImage", title: "Structure", inputs: [], outputs: [{ name: "IMAGE", type: "IMAGE", links: [1] }] },
    { id: 8, type: "SaveImage", inputs: [{ name: "images", type: "IMAGE", link: 1 }], outputs: [] },
  ],
  links: [[1, 4, 0, 8, 0, "IMAGE"]],
});

const refusal = (kind: Schemas["ErrorKind"], message: string, status = 422) =>
  Response.json({ error: { kind, message } } satisfies Schemas["ErrorResponse"], { status });

const incompleteByDefault: FakeReadiness = {
  kind: "incomplete",
  problems: [{ code: "node_types_unavailable", subject: "node types", message: "No source of installed node types is configured, so this version cannot be checked against them." }],
};

function graphOf(workflow: string): Schemas["WorkflowGraph"] {
  const document = JSON.parse(workflow) as { nodes: { id: number; type: string; title?: string }[]; links: unknown[][] };
  const slots = document.nodes
    .filter((node) => node.type === "LoadImage" || node.type === "LoadImageMask")
    .map((node) => node.title?.trim() || `${node.type} ${node.id}`);
  return {
    nodes: document.nodes.map((node) => ({ id: String(node.id), type: node.type, title: node.title ?? null })),
    links: document.links.map((link) => ({ from_node: String(link[1]), to_node: String(link[3]), type: String(link[5] ?? "") })),
    image_slots: [...new Set(slots)],
  };
}

function isUiWorkflow(text: string): boolean {
  try {
    const document = JSON.parse(text) as { nodes?: unknown; links?: unknown };
    return Array.isArray(document.nodes) && Array.isArray(document.links);
  } catch {
    return false;
  }
}

/** Versions are kept newest first, as the studio lists them. Ids are 40 characters, as a commit's are. */
export function fakeProposal(
  references: FakeReferenceLike[],
  seeds: FakeVersionSeed[] = [],
  base = "/api/project/proposal",
  /** What the studio reports for a version the operator saves. Incomplete when unset. */
  saveReadiness?: FakeReadiness,
) {
  const versions: StoredVersion[] = [];
  const viewOf = (version: StoredVersion): Schemas["VersionView"] => ({
    id: version.id,
    saved_at: version.saved_at,
    source: version.source,
    readiness: version.readiness,
    run_config: version.run_config,
    graph: version.graph,
  });

  function build(
    request: Omit<FakeSave, "checks"> & { checks: Record<string, unknown>[] },
    readiness?: FakeReadiness,
    source: Source = "operator",
  ): StoredVersion {
    const workflow = request.workflow ?? versions[0]?.workflow ?? "";
    const bindings = request.bindings.map((binding) => ({
      ...binding,
      purpose: references.find((reference) => reference.id === binding.reference_id)?.purpose ?? "",
    }));
    const version: StoredVersion = {
      id: String(versions.length + 1).repeat(40),
      saved_at: "2026-12-15T09:00:00Z",
      readiness: readiness ?? incompleteByDefault,
      run_config: {
        format: 1,
        workflow: { path: "workflows/baseline.json" },
        bindings,
        intended_change: { kind: "baseline_only" },
        evaluation: { version: "eval-1", checks: request.checks as Schemas["Check"][] },
        budget: { seeds: request.seeds, output_count: request.output_count },
      } satisfies Schemas["RunConfig"],
      graph: graphOf(workflow),
      workflow,
      source,
    };
    return version;
  }

  for (const seed of seeds)
    versions.unshift(
      build(
        { workflow: sampleWorkflow, bindings: [], checks: [], seeds: [], output_count: null, ...seed },
        seed.readiness,
        seed.source,
      ),
    );

  /** The agent drafts a version: the studio stores it as the newest, attributed to the agent. */
  function draft(seed: FakeVersionSeed = {}): StoredVersion {
    const version = build(
      { workflow: sampleWorkflow, bindings: [], checks: [], seeds: [], output_count: null, ...seed },
      seed.readiness,
      "agent",
    );
    versions.unshift(version);
    return version;
  }

  async function handle(path: string, request: Request): Promise<Response | null> {
    if (path === `${base}/versions` && request.method === "GET")
      return Response.json({
        versions: versions.map(({ id, saved_at, source, readiness }) => ({ id, saved_at, source, readiness })),
      } satisfies Schemas["VersionList"]);
    if (path === `${base}/versions` && request.method === "POST") {
      const body = (await request.json()) as FakeSave;
      const workflow = body.workflow ?? versions[0]?.workflow;
      if (workflow === undefined) return refusal("proposal_invalid", "Supply a workflow file to create the proposal.");
      if (!isUiWorkflow(workflow)) return refusal("workflow_invalid", "That file is not a UI-format ComfyUI workflow.");
      const latest = versions[0];
      const candidate = build(body, saveReadiness);
      if (latest && JSON.stringify(latest.run_config) === JSON.stringify(candidate.run_config) && latest.workflow === workflow)
        return Response.json({ created: false, version: viewOf(latest) } satisfies Schemas["SaveResult"]);
      versions.unshift(candidate);
      return Response.json({ created: true, version: viewOf(candidate) } satisfies Schemas["SaveResult"]);
    }
    const one = path.startsWith(`${base}/versions/`) ? path.slice(`${base}/versions/`.length).match(/^([^/]+)$/) : null;
    if (one && request.method === "GET") {
      const found = versions.find((version) => version.id === one[1]);
      return found ? Response.json(viewOf(found) satisfies Schemas["VersionView"]) : refusal("proposal_version_not_found", "There is no such version.", 404);
    }
    return null;
  }

  /** The newest stored version, as the studio would read it for a run config. */
  const latest = () => versions[0];

  return { handle, draft, latest };
}

/** The Integration proposal routes of a studio whose only stored version is `id`, so a card test shows that version as displayed. */
export function onlyVersionRoute(id: string, path: string): Response | null {
  const version: Schemas["VersionView"] = { id, saved_at: "2026-12-15T09:00:00Z", source: "operator", readiness: { kind: "ready" }, run_config: null, graph: null };
  if (path === "/api/project/proposal/versions") return Response.json({ versions: [{ id, saved_at: version.saved_at, source: version.source, readiness: version.readiness }] });
  if (path === `/api/project/proposal/versions/${id}`) return Response.json(version);
  return null;
}
