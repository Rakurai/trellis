import { useState } from "react";
import { Alert, Box, Button, Chip, CircularProgress, Link, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Typography } from "@mui/material";
import { Link as RouterLink } from "react-router-dom";
import { mono, recordedText, sectionLabel } from "./browseStyles";
import { ExperimentComparison } from "./Comparison";
import { OutputEvidenceDetails, Outputs, RetainedPicture } from "./RetainedImages";
import {
  type BaselinePage,
  type ExperimentPage,
  type RetainedImage,
  type RetainedOutput,
  type RunBaseline,
  type RunThread,
  type RecordedMetric,
  useBaseline,
  useExperiment,
  useRunList,
} from "./runQueries";

/** The browse address a sidebar or page selection comes from: a run, its baseline, or one of its experiments by commit. */
export type RunSelection = { runId: string; commit: string | null; baseline: boolean };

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
              aria-label={run.branch}
              aria-current={run.id === openRunId ? "page" : undefined}
              underline="none"
              sx={{ p: "7px 10px", borderRadius: "7px", display: "block", bgcolor: run.id === openRunId ? "#22262D" : "transparent", color: "text.primary" }}
            >
              <BranchLabel branch={run.branch} />
            </Link>
          </Box>
        ))}
      </Box>
    </>
  );
}

/**
 * A branch whose last path segment is the part that tells runs apart. The leading segments shrink with an ellipsis when the
 * sidebar is narrow and the last segment never does, so a shared prefix cannot hide the difference. The link's own name stays the whole branch.
 */
function BranchLabel({ branch }: { branch: string }) {
  const cut = branch.lastIndexOf("/") + 1;
  return (
    <Typography component="span" sx={{ display: "flex", fontSize: 13, fontWeight: 600 }}>
      <Box component="span" sx={{ minWidth: 0, flexShrink: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
        {branch.slice(0, cut)}
      </Box>
      <Box component="span" sx={{ flexShrink: 0, whiteSpace: "nowrap" }}>
        {branch.slice(cut)}
      </Box>
    </Typography>
  );
}

/** The body of the workspace region for a browse address: a run's experiments, or one experiment. Read-only; it offers no control. */
export function RunsBody({ selection }: { selection: RunSelection }) {
  return (
    <Box sx={{ p: 3 }}>
      {selection.baseline ? (
        <BaselinePanel runId={selection.runId} />
      ) : selection.commit === null ? (
        <RunPage runId={selection.runId} />
      ) : (
        <ExperimentPanel runId={selection.runId} commit={selection.commit} />
      )}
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
      <BaselineSection run={run} />
      <Typography sx={{ ...sectionLabel, pb: "6px" }}>Experiments</Typography>
      {run.experiments.length === 0 && <Typography sx={{ fontSize: 13, color: "text.secondary", pb: "6px" }}>This run records no experiments yet.</Typography>}
      <Box component="ul" aria-label="Experiments" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: "4px", maxWidth: 640 }}>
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
              <Box sx={{ display: "flex", alignItems: "center", gap: "10px", flexShrink: 0 }}>
                <Chip label={experiment.outcome} size="small" sx={{ height: 22, fontSize: 11.5, fontWeight: 500, border: "1px solid #3A3F47", bgcolor: "transparent" }} />
                <Typography component="span" sx={{ fontSize: 12, color: "text.secondary" }}>
                  {eligibilityWords(experiment.eligible)}
                </Typography>
              </Box>
            </Link>
          </Box>
        ))}
      </Box>
    </Box>
  );
}

/** Eligibility as the record states it, apart from its outcome. A record that states none is unknown, never not eligible. */
export function eligibilityWords(eligible: boolean | null): string {
  if (eligible === null) return "eligibility not stated";
  return eligible ? "eligible" : "not eligible";
}

/** Whether the run recorded a measured baseline, in words. */
function BaselineSection({ run }: { run: RunThread }) {
  return (
    <Box component="section" aria-label="Baseline" sx={{ mb: 2.5, maxWidth: 520 }}>
      <Typography sx={{ ...sectionLabel, pb: "6px" }}>Baseline</Typography>
      <BaselineSummary baseline={run.baseline} runId={run.id} />
    </Box>
  );
}

function BaselineSummary({ baseline, runId }: { baseline: RunBaseline; runId: string }) {
  switch (baseline.status) {
    case "measured":
      return (
        <Box>
          <Typography sx={{ fontSize: 13 }}>Measured baseline</Typography>
          <Typography sx={{ fontSize: 13, color: "text.secondary", mb: 0.5 }}>{measureWords(baseline.primary_metric, baseline.primary_value)}</Typography>
          <Link component={RouterLink} to={`/runs/${runId}/baseline`} sx={{ fontSize: 13 }}>
            Open the baseline
          </Link>
        </Box>
      );
    case "not_recorded":
      return <Typography sx={{ fontSize: 13 }}>This run records no baseline.</Typography>;
  }
}

/** A recorded measure, zero included; a record that states no metric or value says that instead of showing a placeholder number. */
function measureWords(metric: string | null, value: number | null): string {
  if (metric === null || value === null) return "The record states no primary measure.";
  return `${metric}: ${Number.isInteger(value) ? value.toFixed(1) : String(value)}`;
}

function BaselinePanel({ runId }: { runId: string }) {
  const baseline = useBaseline(runId);
  return (
    <Box>
      <Link component={RouterLink} to={`/runs/${runId}`} sx={{ fontSize: 13 }}>
        Back to the run
      </Link>
      {baseline.isPending && <Pending label="Loading baseline" />}
      {baseline.isError && (
        <Alert severity="error" sx={{ mt: 2 }}>
          {baseline.error.message}
        </Alert>
      )}
      {baseline.data?.kind === "missing" && (
        <Alert severity="info" sx={{ mt: 2 }}>
          {baseline.data.words}
        </Alert>
      )}
      {baseline.data?.kind === "found" && <Baseline page={baseline.data.page} />}
    </Box>
  );
}

function Baseline({ page }: { page: BaselinePage }) {
  return (
    <Box component="section" aria-label="Baseline" sx={{ mt: 2 }}>
      <Typography component="h2" sx={{ fontSize: 16, fontWeight: 600, mb: 0.5 }}>
        Baseline
      </Typography>
      <Typography sx={{ fontSize: 12.5, color: "text.secondary", mb: 0.5 }}>{page.run.branch}</Typography>
      <Typography sx={{ fontSize: 13, mb: 0.5 }}>{measureWords(page.primary_metric, page.primary_value)}</Typography>
      <Typography sx={{ ...mono, mb: 2 }}>{page.commit}</Typography>
      {page.outputs.length > 1 ? <Outputs outputs={page.outputs} /> : <SingleOutput page={page} alt="Output of the baseline" />}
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
  const pictures = page.outputs.length > 1 ? <Outputs outputs={page.outputs} thumb /> : <SingleOutput page={page} alt={`Output of ${page.experiment}`} thumb />;
  return (
    <Box component="section" aria-label={page.experiment} sx={{ mt: 2 }}>
      <Box sx={{ display: "flex", alignItems: "center", flexWrap: "wrap", columnGap: "12px", mb: 1.5 }}>
        <Typography component="h2" sx={{ fontSize: 16, fontWeight: 600 }}>
          {page.experiment}
        </Typography>
        <Chip label={page.outcome} size="small" sx={{ height: 22, fontSize: 11.5, fontWeight: 500, border: "1px solid #3A3F47", bgcolor: "transparent" }} />
        <Typography sx={{ fontSize: 13, color: "text.secondary" }}>{eligibilityWords(page.eligible)}</Typography>
      </Box>
      {/* The subject and the record's own narrative share one row, so the comparison below starts high on the page. */}
      <Box sx={{ display: "grid", gap: 2, gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", alignItems: "start", mb: 2 }}>
        <MessageSubject branch={page.run.branch} commit={page.commit} />
        <RecordedProse label="Hypothesis" text={page.hypothesis} absent="No hypothesis recorded" />
        <RecordedProse label="Lesson" text={page.lesson} absent="No lesson recorded" />
      </Box>
      {page.abandonment !== null && (
        <Box sx={{ mb: 2, maxWidth: 720 }}>
          <Typography sx={{ fontSize: 13, fontWeight: 600 }}>Abandoned</Typography>
          <Typography tabIndex={0} sx={{ fontSize: 13, color: "text.secondary", whiteSpace: "pre-wrap", overflowWrap: "anywhere", ...BOUNDED }}>
            {page.abandonment.reason === null ? "The record states no reason." : `Reason: ${page.abandonment.reason}`}
          </Typography>
        </Box>
      )}
      <RecordedDetails page={page} />
      <ExperimentComparison key={page.commit} run={page.run} commit={page.commit} experiment={page.experiment} selectedImages={pictures} />
      <Box sx={{ mt: 3 }}>
        <MetricsTable metrics={page.metrics} />
      </Box>
    </Box>
  );
}

/** The one slot of a record, with the evidence its manifest records beside the picture or the studio's words for its absence. */
function SingleOutput({ page, alt, thumb = false }: { page: { image: RetainedImage; outputs: RetainedOutput[] }; alt: string; thumb?: boolean }) {
  return (
    <>
      <RetainedPicture image={page.image} alt={alt} thumb={thumb} />
      {page.outputs.map((output, position) => (
        <OutputEvidenceDetails key={position} evidence={output.evidence} label={alt} />
      ))}
    </>
  );
}

/** Long recorded text and long metric lists scroll inside a bounded box, keyboard reachable, so the comparison stays in view. */
const BOUNDED = { maxHeight: 140, overflow: "auto" } as const;

/** A narrative the record states, as written, or the plain words that it states none. An absent narrative says nothing about edits. */
function RecordedProse({ label, text, absent }: { label: string; text: string | null; absent: string }) {
  return (
    <Box component="section" aria-label={label} sx={{ minWidth: 0 }}>
      <Typography sx={{ ...sectionLabel, pb: "4px" }}>{label}</Typography>
      {text === null ? (
        <Typography sx={{ fontSize: 13, color: "text.secondary" }}>{absent}</Typography>
      ) : (
        // A long narrative scrolls inside its own bounded box, so it cannot push the images and diff out of view.
        <Box role="group" tabIndex={0} aria-label={`${label} text`} sx={BOUNDED}>
          <Typography sx={{ fontSize: 13, whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{text}</Typography>
        </Box>
      )}
    </Box>
  );
}

/** Before and after for every metric name the record states. A finite zero is `0`; a value its set omits is `not measured`. */
function MetricsTable({ metrics }: { metrics: RecordedMetric[] }) {
  return (
    <Box component="section" aria-label="Metrics" sx={{ maxWidth: 720 }}>
      <Typography sx={{ ...sectionLabel, pb: "4px" }}>Metrics</Typography>
      {metrics.length === 0 ? (
        <Typography sx={{ fontSize: 13, color: "text.secondary" }}>This record states no metrics.</Typography>
      ) : (
        <TableContainer tabIndex={0} aria-label="Recorded metrics scroll area" sx={{ maxHeight: 220 }}>
          <Table size="small" stickyHeader aria-label="Recorded metrics">
            <TableHead>
              <TableRow>
                <TableCell>Metric</TableCell>
                <TableCell>Before</TableCell>
                <TableCell>After</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {metrics.map((metric) => (
                <TableRow key={metric.name}>
                  <TableCell component="th" scope="row" sx={{ overflowWrap: "anywhere" }}>
                    {metric.name}
                  </TableCell>
                  <TableCell>{metric.before.status === "measured" ? String(metric.before.value) : "not measured"}</TableCell>
                  <TableCell>{metric.after.status === "measured" ? String(metric.after.value) : "not measured"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </Box>
  );
}

/**
 * What the record's manifest states of the result, as ordinary text. It opens from a control so the page stays compact, and
 * it only displays what was recorded.
 */
function RecordedDetails({ page }: { page: ExperimentPage }) {
  const [open, setOpen] = useState(false);
  const stated = [
    ["Failure", page.manifest?.failure],
    ["Prose", page.manifest?.prose],
  ] as const;
  return (
    <Box sx={{ mb: 2, maxWidth: 480 }}>
      <Button size="small" aria-expanded={open} aria-controls="recorded-details" onClick={() => setOpen(!open)}>
        Recorded details
      </Button>
      {open && (
        <Box id="recorded-details" sx={{ mt: 1 }}>
          {stated.every(([, value]) => !value) && <Typography sx={{ fontSize: 13, color: "text.secondary" }}>The manifest states no failure or prose.</Typography>}
          {stated.map(([name, value]) =>
            value ? (
              <Box key={name} sx={{ mt: 1 }}>
                <Typography sx={{ ...sectionLabel, pb: "4px" }}>{`Manifest ${name.toLowerCase()}`}</Typography>
                <Box component="pre" sx={recordedText}>{JSON.stringify(value, null, 2)}</Box>
              </Box>
            ) : null,
          )}
        </Box>
      )}
    </Box>
  );
}

/**
 * What a message from this workspace would refer to: this run's branch and this experiment's full commit, both read from the
 * address and so fixed while the branch advances. It is a statement only; nothing here sends, launches or stores a message.
 */
function MessageSubject({ branch, commit }: { branch: string; commit: string }) {
  return (
    <Box component="section" aria-label="Message subject" sx={{ minWidth: 0, p: "8px 12px", border: "1px solid #2A2E35", borderRadius: "8px" }}>
      <Typography sx={{ ...sectionLabel, pb: "4px" }}>Message subject (read only)</Typography>
      <Typography sx={{ fontSize: 12.5, color: "text.secondary" }}>{branch}</Typography>
      <Typography sx={mono}>{commit}</Typography>
    </Box>
  );
}
