import { Alert, Box, Chip, CircularProgress, Link, Typography } from "@mui/material";
import { Link as RouterLink } from "react-router-dom";
import { type ExperimentPage, type RetainedImage, type RetainedOutput, type RunThread, useExperiment, useRunList } from "./runQueries";

const sectionLabel = {
  fontSize: 11,
  fontWeight: 600,
  letterSpacing: ".07em",
  textTransform: "uppercase",
  color: "#9097A1",
} as const;

/** The browse address a sidebar or page selection comes from; null where the address names no run. */
export type RunSelection = { runId: string; commit: string | null };

/** The target's run threads, one link per run branch, marked while open. Nothing is shown for a project that records no run. */
export function RunList({ openRunId }: { openRunId: string | undefined }) {
  const runs = useRunList();
  if (runs.isError) return <Typography role="alert" sx={{ p: "7px 10px", fontSize: 13, color: "error.main" }}>{runs.error.message}</Typography>;
  if (!runs.data || runs.data.length === 0) return null;
  return (
    <>
      <Typography sx={{ ...sectionLabel, p: "10px 10px 6px" }}>Runs</Typography>
      <Box component="ul" aria-label="Runs" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: "2px" }}>
        {runs.data.map((run) => (
          <Box component="li" key={run.id}>
            <Link
              component={RouterLink}
              to={`/runs/${run.id}`}
              aria-current={run.id === openRunId ? "page" : undefined}
              underline="none"
              sx={{ p: "7px 10px", borderRadius: "7px", display: "block", bgcolor: run.id === openRunId ? "#22262D" : "transparent", color: "text.primary" }}
            >
              <Typography noWrap sx={{ fontSize: 13, fontWeight: 600 }}>{run.branch}</Typography>
            </Link>
          </Box>
        ))}
      </Box>
    </>
  );
}

/** The body of the workspace region for a browse address: a run's experiments, or one experiment. Read-only; it offers no control. */
export function RunsBody({ selection }: { selection: RunSelection }) {
  return (
    <Box sx={{ p: 3 }}>
      {selection.commit === null ? <RunPage runId={selection.runId} /> : <ExperimentPanel runId={selection.runId} commit={selection.commit} />}
    </Box>
  );
}

function Pending({ label }: { label: string }) {
  return <CircularProgress aria-label={label} sx={{ display: "block", mt: 3 }} />;
}

function RunPage({ runId }: { runId: string }) {
  const runs = useRunList();
  if (runs.isPending) return <Pending label="Loading run" />;
  if (runs.isError) return <Alert severity="error">{runs.error.message}</Alert>;
  const run = runs.data.find((candidate) => candidate.id === runId);
  // The address alone selects a run: one the list does not hold is explained, and no other run stands in for it.
  if (!run) return <Alert severity="error">This project records no run at that address.</Alert>;
  return <RunExperiments run={run} />;
}

function RunExperiments({ run }: { run: RunThread }) {
  return (
    <Box component="section" aria-label={run.branch}>
      <Typography component="h2" sx={{ fontSize: 16, fontWeight: 600, mb: 1.5 }}>
        {run.branch}
      </Typography>
      <Typography sx={{ ...sectionLabel, pb: "6px" }}>Experiments</Typography>
      <Box component="ul" aria-label="Experiments" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: "4px", maxWidth: 520 }}>
        {run.experiments.map((experiment) => (
          <Box component="li" key={experiment.commit}>
            <Link
              component={RouterLink}
              to={`/runs/${run.id}/experiments/${experiment.commit}`}
              underline="none"
              sx={{
                p: "8px 12px",
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: "12px",
                bgcolor: "#1C1F24",
                border: "1px solid #2A2E35",
                borderRadius: "10px",
                color: "text.primary",
                fontSize: 13,
              }}
            >
              <span>{experiment.experiment}</span>
              <Chip label={experiment.outcome} size="small" sx={{ height: 22, fontSize: 11.5, fontWeight: 500, border: "1px solid #3A3F47", bgcolor: "transparent" }} />
            </Link>
          </Box>
        ))}
      </Box>
    </Box>
  );
}

function ExperimentPanel({ runId, commit }: { runId: string; commit: string }) {
  const experiment = useExperiment(runId, commit);
  return (
    <Box>
      <Link component={RouterLink} to={`/runs/${runId}`} sx={{ fontSize: 13 }}>
        Back to the run
      </Link>
      {experiment.isPending && <Pending label="Loading experiment" />}
      {experiment.isError && (
        <Alert severity="error" sx={{ mt: 2 }}>
          {experiment.error.message}
        </Alert>
      )}
      {experiment.data && <Experiment page={experiment.data} />}
    </Box>
  );
}

function Experiment({ page }: { page: ExperimentPage }) {
  return (
    <Box component="section" aria-label={page.experiment} sx={{ mt: 2 }}>
      <Typography component="h2" sx={{ fontSize: 16, fontWeight: 600, mb: 0.5 }}>
        {page.experiment}
      </Typography>
      <Typography sx={{ fontSize: 12.5, color: "text.secondary", mb: 1.5 }}>{page.run.branch}</Typography>
      <Box sx={{ display: "flex", alignItems: "center", gap: "12px", mb: 2 }}>
        <Chip label={page.outcome} size="small" sx={{ height: 22, fontSize: 11.5, fontWeight: 500, border: "1px solid #3A3F47", bgcolor: "transparent" }} />
        <Typography sx={{ fontFamily: "'JetBrains Mono', ui-monospace, Menlo, monospace", fontSize: 12 }}>{page.commit}</Typography>
      </Box>
      {page.outputs.length > 1 ? <Outputs outputs={page.outputs} /> : <RetainedPicture image={page.image} alt={`Output of ${page.experiment}`} />}
    </Box>
  );
}

function RetainedPicture({ image, alt }: { image: RetainedImage; alt: string }) {
  return image.kind === "available" ? (
    <Box component="img" src={image.url} alt={alt} sx={{ maxWidth: 480, width: "100%", borderRadius: "8px", display: "block" }} />
  ) : (
    <Typography sx={{ fontSize: 13, p: 2, maxWidth: 480, border: "1px dashed #3A3F47", borderRadius: "8px" }}>{image.words}</Typography>
  );
}

/**
 * Every slot of the selected experiment, in the wire's order. The replica names the manifest that holds the slot. A slot whose
 * image does not match its record is not attested as that identity: its node and index are only what it states, and its
 * reason stays in the studio's words. Positions key the items, since a producer may state one identity twice.
 */
function Outputs({ outputs }: { outputs: RetainedOutput[] }) {
  return (
    <Box component="ul" aria-label="Outputs" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: "16px", maxWidth: 480 }}>
      {outputs.map((output, position) => {
        const corrupt = output.image.kind === "unavailable" && output.image.reason === "identity_mismatch";
        const name = corrupt
          ? `Replica ${output.replica} manifest · unverified output stating node ${output.node} · output ${output.index}`
          : `Replica ${output.replica} · node ${output.node} · output ${output.index}`;
        return (
          <Box component="li" key={position}>
            <Typography sx={{ ...sectionLabel, pb: "6px" }}>{`${name} · ${output.result}`}</Typography>
            <RetainedPicture image={output.image} alt={`${name} · ${output.result}`} />
          </Box>
        );
      })}
    </Box>
  );
}
