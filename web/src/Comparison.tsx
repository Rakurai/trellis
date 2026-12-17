import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Alert,
  AlertTitle,
  Box,
  Chip,
  CircularProgress,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import { type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { mono, sectionLabel } from "./browseStyles";
import {
  type ComparedMeasure,
  type ComparisonBase,
  type ComparisonDiff,
  type ComparisonEdits,
  type ComparisonPage,
  type MeasureSide,
  type WorkflowEdit,
  useComparison,
} from "./compareQueries";
import { Outputs, RetainedPicture } from "./RetainedImages";
import { type RunThread, useBaseline, useExperiment, useRunList } from "./runQueries";

/*
 * The selected experiment beside its comparison base (slice #252, S5). Everything here is a statement about recorded revisions:
 * choosing a base changes only this comparison, never the selection or the subject of a message, and nothing offers to edit,
 * launch, accept or integrate. Edits describe workflow source files, not what a render did with them.
 */

const words = { fontSize: 13 } as const;
const muted = { fontSize: 12.5, color: "text.secondary" } as const;

/** What a missing base means, in the studio's terms and with the way out. */
const BASE_UNAVAILABLE = {
  no_measured_parent: "This record has no measured parent: its run has no measured baseline and no earlier passing experiment. Choose a base to compare with.",
  unresolved_parent: "This record's measured parent could not be resolved to one revision of its run, so no base was chosen for it. Choose a base to compare with.",
} as const;

const EDITS_UNAVAILABLE = {
  base_missing: "No edits can be listed because there is no comparison base.",
  source_missing: "No edits can be listed because a workflow source file is missing from one of the two revisions.",
  source_unreadable: "No edits can be listed because a workflow source file in one of the two revisions could not be read safely.",
} as const;

/** Why no unified text is offered. A diff too large to show leaves the edit summary beside it as it was. */
const DIFF_UNAVAILABLE = {
  base_missing: "No diff is offered because there is no comparison base.",
  diff_too_large: "The unified diff is too large to show here, so no part of it is shown. The edit summary beside it still lists the source edits.",
} as const;

type Run = { id: string; branch: string };

export function ExperimentComparison({ run, commit, experiment, selectedImages }: { run: Run; commit: string; experiment: string; selectedImages: ReactNode }) {
  // The chosen base lives in the address, as `?base=<commit>`: a fresh viewer opens the same comparison, back and forward restore
  // each choice, and the path that selects the experiment (and so the message subject) is never touched.
  const [params, setParams] = useSearchParams();
  const chosen = params.get("base");
  const setChosen = (commit: string | null) =>
    setParams((current) => {
      const next = new URLSearchParams(current);
      if (commit === null) next.delete("base");
      else next.set("base", commit);
      return next;
    });
  const comparison = useComparison(run.id, commit, chosen);
  const base = comparison.data?.base;
  return (
    <Box component="section" aria-label="Comparison" sx={{ display: "flex", flexDirection: "column", gap: 3 }}>
      <BasePicker run={run} selected={commit} chosen={chosen} onChoose={setChosen} />
      <Box sx={{ display: "grid", gap: 3, gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", alignItems: "start" }}>
        <Box component="section" aria-label="Selected images" sx={{ minWidth: 0 }}>
          <Typography sx={{ ...sectionLabel, pb: "6px" }}>{`Selected · ${experiment} · ${commit.slice(0, 12)}`}</Typography>
          {selectedImages}
        </Box>
        <Box component="section" aria-label="Base images" sx={{ minWidth: 0 }}>
          <BaseColumn query={comparison} base={base} chosen={chosen} />
        </Box>
      </Box>
      {comparison.data && (
        <>
          <Box sx={{ display: "grid", gap: 3, gridTemplateColumns: "repeat(auto-fit, minmax(380px, 1fr))", alignItems: "start" }}>
            <EditSummary edits={comparison.data.edits} />
            <SourceDiff diff={comparison.data.diff} />
          </Box>
          <Box sx={{ display: "grid", gap: 3, gridTemplateColumns: "repeat(auto-fit, minmax(380px, 1fr))", alignItems: "start" }}>
            <Measures measures={comparison.data.measures} base={comparison.data.base} runId={run.id} />
            <Checks checks={comparison.data.checks} evidenceRef={comparison.data.evidenceRef} />
          </Box>
        </>
      )}
    </Box>
  );
}

/** The base a user may compare with: this run's own records first, then every other run's. A choice is a commit the project records. */
function BasePicker({ run, selected, chosen, onChoose }: { run: Run; selected: string; chosen: string | null; onChoose: (commit: string | null) => void }) {
  const runs = useRunList();
  const groups = baseGroups(runs.data ?? [], run.id, selected);
  return (
    <TextField
      select
      size="small"
      label="Compare with"
      value={chosen ?? ""}
      onChange={(event) => onChoose(event.target.value === "" ? null : event.target.value)}
      helperText={runs.isError ? "The project's other revisions did not load." : undefined}
      sx={{ maxWidth: 420 }}
      slotProps={{ select: { native: true }, inputLabel: { shrink: true } }}
    >
      <option value="">Measured parent (automatic)</option>
      {chosen !== null && !groups.some((group) => group.options.some((option) => option.commit === chosen)) && (
        <option value={chosen}>{`Unrecorded revision ${chosen.slice(0, 12)}`}</option>
      )}
      {groups.map((group) => (
        <optgroup key={group.branch} label={group.branch}>
          {group.options.map((option) => (
            <option key={option.commit} value={option.commit}>
              {option.label}
            </option>
          ))}
        </optgroup>
      ))}
    </TextField>
  );
}

type BaseOption = { commit: string; label: string };

function baseGroups(runs: RunThread[], ownId: string, selected: string): { branch: string; options: BaseOption[] }[] {
  const ordered = [...runs.filter((run) => run.id === ownId), ...runs.filter((run) => run.id !== ownId)];
  return ordered
    .map((run) => {
      const options: BaseOption[] = [];
      if (run.baseline.kind === "measured") options.push({ commit: run.baseline.commit, label: "Run baseline" });
      if (run.baseline.kind === "unmeasured_start") options.push({ commit: run.baseline.commit, label: "Run start (not measured)" });
      for (const experiment of run.experiments) {
        if (experiment.commit !== selected) options.push({ commit: experiment.commit, label: `${experiment.experiment} · ${experiment.outcome}` });
      }
      return { branch: run.branch, options };
    })
    .filter((group) => group.options.length > 0);
}

function BaseColumn({ query, base, chosen }: { query: { isPending: boolean; isError: boolean; error: Error | null }; base: ComparisonBase | undefined; chosen: string | null }) {
  if (query.isPending) return <CircularProgress aria-label="Loading comparison" sx={{ display: "block", mt: 1 }} />;
  // A chosen base the studio cannot give is shown as absent. No measured parent or latest result stands in for it.
  if (query.isError || !base) {
    return (
      <Alert severity="error">
        {chosen !== null && <AlertTitle>The chosen base is not available</AlertTitle>}
        {query.error?.message ?? "The comparison did not load."}
      </Alert>
    );
  }
  return (
    <Box>
      <Typography sx={{ ...sectionLabel, pb: "6px" }}>Comparison base</Typography>
      <BaseStatement base={base} />
      <Box sx={{ mt: 1.5 }}>
        <BaseImages base={base} />
      </Box>
    </Box>
  );
}

/** Which base this is, in words: the measured parent (and how it was named), or the base the user selected. */
function BaseStatement({ base }: { base: ComparisonBase }) {
  if (base.kind === "unavailable") return <Alert severity="info">{BASE_UNAVAILABLE[base.reason]}</Alert>;
  const record = base.experiment ?? (base.record === "baseline" ? "Run baseline" : "Run start (not measured)");
  return (
    <Box>
      <Typography sx={{ ...words, fontWeight: 600 }}>{base.kind === "measured_parent" ? "Measured parent" : "Selected base"}</Typography>
      <Typography sx={words}>{record}</Typography>
      {base.kind === "measured_parent" && (
        <Typography sx={muted}>{base.basis === "recorded" ? "Basis: recorded by the record itself" : "Basis: derived from the run's history"}</Typography>
      )}
      <Typography sx={muted}>{base.run.branch}</Typography>
      <Typography sx={mono}>{`Commit ${base.commit}`}</Typography>
    </Box>
  );
}

function BaseImages({ base }: { base: ComparisonBase }) {
  if (base.kind === "unavailable") return null;
  switch (base.record) {
    case "experiment":
      return <BaseExperimentImages runId={base.run.id} commit={base.commit} name={base.experiment ?? "the base"} />;
    case "baseline":
      return <BaseBaselineImages runId={base.run.id} />;
    case "start":
      return <Typography sx={words}>This run's start was not measured, so it holds no image.</Typography>;
  }
}

function BaseExperimentImages({ runId, commit, name }: { runId: string; commit: string; name: string }) {
  const experiment = useExperiment(runId, commit);
  if (experiment.isPending) return <CircularProgress aria-label="Loading base images" />;
  if (experiment.isError) return <Alert severity="error">{experiment.error.message}</Alert>;
  const { outputs, image } = experiment.data;
  return outputs.length > 1 ? <Outputs outputs={outputs} label="Base slots" side="Base · " thumb /> : <RetainedPicture image={image} alt={`Base image of ${name}`} thumb />;
}

function BaseBaselineImages({ runId }: { runId: string }) {
  const baseline = useBaseline(runId);
  if (baseline.isPending) return <CircularProgress aria-label="Loading base images" />;
  if (baseline.isError) return <Alert severity="error">{baseline.error.message}</Alert>;
  if (baseline.data.kind === "missing") return <Typography sx={words}>{baseline.data.words}</Typography>;
  const { outputs, image } = baseline.data.page;
  return outputs.length > 1 ? <Outputs outputs={outputs} label="Base slots" side="Base · " thumb /> : <RetainedPicture image={image} alt="Base image of the run baseline" thumb />;
}

function EditSummary({ edits }: { edits: ComparisonEdits }) {
  return (
    <Box component="section" aria-label="Edit summary" sx={{ minWidth: 0 }}>
      <Typography sx={{ ...sectionLabel, pb: "6px" }}>Workflow source edits</Typography>
      <Typography sx={{ ...muted, pb: 1 }}>These are edits to the workflow's source files. They do not say what a render actually did.</Typography>
      {edits.kind === "unavailable" ? (
        <Alert severity="info">{EDITS_UNAVAILABLE[edits.reason]}</Alert>
      ) : edits.changes.length === 0 ? (
        <Typography sx={words}>No workflow edits: the source files of the two revisions hold the same inputs.</Typography>
      ) : (
        <TableContainer tabIndex={0} aria-label="Edits to workflow inputs" sx={{ maxWidth: "100%" }}>
          <Table size="small" aria-label="Workflow edits">
            <TableHead>
              <TableRow>
                {["Node", "Class type", "Input", "Change", "Before", "After"].map((heading) => (
                  <TableCell key={heading}>{heading}</TableCell>
                ))}
              </TableRow>
            </TableHead>
            <TableBody>
              {edits.changes.map((edit, position) => (
                <EditRow key={position} edit={edit} />
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </Box>
  );
}

function EditRow({ edit }: { edit: WorkflowEdit }) {
  return (
    <TableRow>
      <TableCell>{edit.node}</TableCell>
      <TableCell>{edit.classType ?? "unknown class"}</TableCell>
      <TableCell sx={mono}>{edit.input}</TableCell>
      <TableCell>{edit.change}</TableCell>
      <TableCell sx={{ ...mono, wordBreak: "break-all" }}>{edit.before ?? "none"}</TableCell>
      <TableCell sx={{ ...mono, wordBreak: "break-all" }}>{edit.after ?? "none"}</TableCell>
    </TableRow>
  );
}

/** The unified diff as plain text in an expandable region. React renders it as text, so no markup in it is interpreted. */
function SourceDiff({ diff }: { diff: ComparisonDiff }) {
  return (
    <Box component="section" aria-label="Source diff" sx={{ minWidth: 0 }}>
      <Typography sx={{ ...sectionLabel, pb: "6px" }}>Source diff</Typography>
      {diff.kind === "unavailable" ? (
        <Alert severity="info">{DIFF_UNAVAILABLE[diff.reason]}</Alert>
      ) : diff.text === "" ? (
        <Typography sx={words}>The diff is empty: the workflow source files are identical in the two revisions.</Typography>
      ) : (
        <Accordion disableGutters slotProps={{ transition: { unmountOnExit: true } }}>
          <AccordionSummary expandIcon={<span aria-hidden="true">▾</span>} sx={{ fontSize: 13 }}>
            Show the unified diff
          </AccordionSummary>
          <AccordionDetails>
            <Box component="pre" tabIndex={0} aria-label="Unified diff text" sx={{ ...mono, m: 0, overflow: "auto", whiteSpace: "pre", maxHeight: 420 }}>
              {diff.text}
            </Box>
          </AccordionDetails>
        </Accordion>
      )}
    </Box>
  );
}

/** Both sides as recorded, name always shown. Nothing is subtracted, ranked or judged: unlike or unmeasured scales are not comparable. */
function Measures({ measures, base, runId }: { measures: ComparedMeasure[]; base: ComparisonBase; runId: string }) {
  const otherRun = base.kind !== "unavailable" && base.run.id !== runId;
  return (
    <Box component="section" aria-label="Measures" sx={{ minWidth: 0 }}>
      <Typography sx={{ ...sectionLabel, pb: "6px" }}>Measures</Typography>
      <Typography sx={{ ...muted, pb: 1 }}>
        Shown as recorded for each revision, not ranked. Different measures are not on a common scale.
        {otherRun ? " The base belongs to another run, so its measures may use a different scale." : ""}
      </Typography>
      {measures.length === 0 ? (
        <Typography sx={words}>Neither revision records a measure.</Typography>
      ) : (
        <TableContainer>
          <Table size="small" aria-label="Measures of both revisions">
            <TableHead>
              <TableRow>
                <TableCell>Measure</TableCell>
                <TableCell>Selected</TableCell>
                <TableCell>Base</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {measures.map((measure) => (
                <TableRow key={measure.name}>
                  <TableCell component="th" scope="row">
                    {measure.name}
                  </TableCell>
                  <TableCell>{side(measure.selected)}</TableCell>
                  <TableCell>{side(measure.base)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </Box>
  );
}

function side(measure: MeasureSide): string {
  return measure.kind === "measured" ? String(measure.value) : "not measured";
}

const STATUS_COLOR = { passed: "success", failed: "error", unverified: "warning" } as const;

/** Check status in words as well as color, and the evidence reference as text only. A check informs the reader and selects nothing. */
function Checks({ checks, evidenceRef }: { checks: ComparisonPage["checks"]; evidenceRef: string | null }) {
  return (
    <Box component="section" aria-label="Checks" sx={{ minWidth: 0 }}>
      <Typography sx={{ ...sectionLabel, pb: "6px" }}>Checks</Typography>
      {checks.length === 0 ? (
        <Typography sx={words}>This record states no checks.</Typography>
      ) : (
        <Box component="ul" aria-label="Check status" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: "6px" }}>
          {checks.map((check) => (
            <Box component="li" key={check.name} sx={{ display: "flex", alignItems: "center", gap: "10px" }}>
              <Chip label={check.status} color={STATUS_COLOR[check.status]} variant="outlined" size="small" />
              <Typography sx={words}>{check.name}</Typography>
            </Box>
          ))}
        </Box>
      )}
      <Typography sx={{ ...muted, mt: 1.5 }}>{evidenceRef === null ? "No evidence reference is recorded." : `Evidence reference: ${evidenceRef}`}</Typography>
    </Box>
  );
}
