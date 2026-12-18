import { Box, Typography } from "@mui/material";
import type { ReactNode } from "react";
import type { components } from "./api/schema";
import { shortId, type VersionView } from "./proposalQueries";

type Check = components["schemas"]["Check"];
type RunConfig = components["schemas"]["RunConfig"];

const kindWords = {
  score_axis: "Score axis",
  required_element: "Required element",
  optional_element: "Optional element",
  forbidden_element: "Forbidden element",
} as const;

const plainList = { listStyle: "none", m: 0, p: 0, display: "flex", flexDirection: "column", gap: 1 } as const;
const subheading = { fontSize: 12.5, fontWeight: 600, color: "text.secondary" } as const;

function Part({ title, id, children }: { title: string; id: string; children: ReactNode }) {
  return (
    <Box>
      <Typography id={id} component="h4" sx={subheading}>
        {title}
      </Typography>{" "}
      {children}
    </Box>
  );
}

function CheckList({ title, id, checks }: { title: string; id: string; checks: Check[] }) {
  return (
    <Part title={title} id={id}>
      {checks.length === 0 ? (
        <Typography color="text.secondary">None</Typography>
      ) : (
        <Box component="ul" aria-labelledby={id} sx={plainList}>
          {checks.map((check) => (
            <li key={check.id}>
              <Typography sx={{ fontWeight: 600 }}>{check.label}</Typography>
              <Typography color="text.secondary">{check.measure ? `${kindWords[check.kind]}: ${check.measure}` : "Measure not stated"}</Typography>
            </li>
          ))}
        </Box>
      )}
    </Part>
  );
}

function renders(count: number | null | undefined): string {
  if (count == null) return "Number of renders not stated";
  return `${count} render${count === 1 ? "" : "s"}`;
}

/**
 * What the displayed version will run, in plain terms. A composition that keeps settings outside the run config passes them as
 * `settings`, and `brief` leaves out the parts such a composition has nothing to say in (the change and the evaluation checks).
 */
export function Summary({
  config,
  settings = [],
  brief = false,
}: {
  config: RunConfig;
  settings?: { name: string; value: string }[];
  brief?: boolean;
}) {
  const checks = config.evaluation.checks;
  return (
    <Box
      component="section"
      aria-label="What this version will run"
      sx={{ display: "flex", flexDirection: "column", gap: 2, p: 2, border: 1, borderColor: "divider", borderRadius: 1 }}
    >
      <Typography component="h3" sx={{ fontSize: 14, fontWeight: 600 }}>
        What this version will run
      </Typography>
      <Part title="References" id="summary-references">
        {config.bindings && config.bindings.length > 0 ? (
          <Box component="ul" aria-labelledby="summary-references" sx={plainList}>
            {config.bindings.map((binding) => (
              <Box component="li" key={binding.slot} aria-label={binding.slot}>
                <Typography component="span" color="text.secondary">
                  {binding.slot}
                </Typography>{" "}
                <Typography component="span">{binding.purpose}</Typography>
              </Box>
            ))}
          </Box>
        ) : (
          <Typography color="text.secondary">No references bound</Typography>
        )}
      </Part>
      {settings.length > 0 && (
        <Part title="Settings" id="summary-settings">
          <Box component="ul" aria-labelledby="summary-settings" sx={plainList}>
            {settings.map((setting) => (
              <li key={setting.name}>
                <Typography component="span" color="text.secondary">
                  {setting.name}
                </Typography>{" "}
                <Typography component="span">{setting.value}</Typography>{" "}
              </li>
            ))}
          </Box>
        </Part>
      )}
      {!brief && (
        <>
          <Part title="Change" id="summary-change">
            <Typography>Baseline only</Typography>
          </Part>
          <CheckList title="Score axes" id="summary-axes" checks={checks.filter((check) => check.kind === "score_axis")} />
          <CheckList
            title="Elements the engine must find"
            id="summary-required"
            checks={checks.filter((check) => check.kind === "required_element")}
          />
          <CheckList
            title="Elements the engine must not find"
            id="summary-forbidden"
            checks={checks.filter((check) => check.kind === "forbidden_element")}
          />
          <CheckList
            title="Elements that are only a preference"
            id="summary-preferred"
            checks={checks.filter((check) => check.kind === "optional_element")}
          />
        </>
      )}
      <Part title="Budget" id="summary-budget">
        <Typography>{renders(config.budget.output_count)}</Typography>
      </Part>
    </Box>
  );
}

const statusColor = { ready: "success.main", incomplete: "warning.main", unreadable: "error.main" } as const;

/** Only a ready version is shown as ready. The word carries the status; the color repeats it. */
export function Readiness({ readiness }: { readiness: VersionView["readiness"] }) {
  const word = { ready: "Ready", incomplete: "Not ready", unreadable: "Unreadable" }[readiness.kind];
  return (
    <Box component="section" aria-label="Readiness" sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
      <Typography component="h3" sx={{ fontSize: 14, fontWeight: 600 }}>
        Readiness
      </Typography>
      <Typography sx={{ fontWeight: 600, color: statusColor[readiness.kind] }}>{word}</Typography>
      {readiness.kind === "incomplete" && (
        <Box component="ul" sx={{ ...plainList, gap: 0.5 }}>
          {readiness.problems.map((problem, index) => (
            <li key={`${problem.code}-${problem.subject}-${index}`}>
              <Typography>{problem.message}</Typography>
            </li>
          ))}
        </Box>
      )}
      {readiness.kind === "unreadable" && <Typography>{readiness.message}</Typography>}
    </Box>
  );
}

function Fact({ name, value }: { name: string; value: string }) {
  return (
    <Box sx={{ display: "flex", gap: 1 }}>
      <Typography component="dt" color="text.secondary">
        {name}
      </Typography>
      <Typography component="dd" sx={{ m: 0 }}>
        {value}
      </Typography>
    </Box>
  );
}

/** The workflow's nodes and links, from the displayed version's own stored workflow. */
export function GraphDetail({ version }: { version: VersionView }) {
  const { graph } = version;
  return (
    <Box component="section" aria-label="Workflow graph" sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
      <Typography color="text.secondary">{`From version ${shortId(version.id)}`}</Typography>
      {graph ? (
        <>
          <Box component="ul" aria-label="Nodes" sx={plainList}>
            {graph.nodes.map((node) => (
              <li key={node.id}>
                <Typography component="span" sx={{ fontWeight: 600 }}>
                  {node.type}
                </Typography>{" "}
                <Typography component="span" color="text.secondary">
                  {node.title ?? "untitled"}
                </Typography>{" "}
                <Typography component="span" color="text.secondary">
                  {`(node ${node.id})`}
                </Typography>
              </li>
            ))}
          </Box>
          <Box component="ul" aria-label="Links" sx={plainList}>
            {graph.links.map((link, index) => (
              <li key={`${link.from_node}-${link.to_node}-${index}`}>
                <Typography>{`Node ${link.from_node} to node ${link.to_node} (${link.type})`}</Typography>
              </li>
            ))}
          </Box>
        </>
      ) : (
        <Typography>The workflow graph is not available for this version.</Typography>
      )}
    </Box>
  );
}

/** Every check in full, from the displayed version's own run config. */
export function EvaluationDetail({ version }: { version: VersionView }) {
  const evaluation = version.run_config?.evaluation;
  return (
    <Box component="section" aria-label="Evaluation detail" sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
      <Typography color="text.secondary">{`From version ${shortId(version.id)}`}</Typography>
      {evaluation ? (
        <>
          <Typography>{`Evaluation version ${evaluation.version}`}</Typography>
          <Box component="ul" aria-label="Evaluation checks" sx={plainList}>
            {evaluation.checks.map((check) => (
              <li key={check.id}>
                <Typography sx={{ fontWeight: 600 }}>{check.label}</Typography>
                <Box component="dl" sx={{ m: 0 }}>
                  <Fact name="Kind" value={kindWords[check.kind]} />
                  <Fact name="Measure" value={check.measure ?? "not stated"} />
                </Box>
              </li>
            ))}
          </Box>
        </>
      ) : (
        <Typography>The evaluation is not available for this version.</Typography>
      )}
    </Box>
  );
}
