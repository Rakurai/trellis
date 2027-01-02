import ChevronRight from "@mui/icons-material/ChevronRight";
import ExpandMore from "@mui/icons-material/ExpandMore";
import ExpandLess from "@mui/icons-material/ExpandLess";
import MoreHoriz from "@mui/icons-material/MoreHoriz";
import {
  Alert,
  Box,
  Button,
  ButtonBase,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  Menu,
  MenuItem,
  TextField,
  Typography,
} from "@mui/material";
import { useState, type MouseEvent, type ReactNode } from "react";
import { renderBlock, singleRender } from "./draws";
import { belongs, reading, stale, useFeed } from "./activity";
import { AddEvaluations } from "./AddEvaluations";
import { Comparison } from "./Comparison";
import { changePictures, workspacePictures } from "./pictureData";
import {
  Diagnostics,
  correctionLabel,
  diagnosticMessage,
  failureEvidence,
  RunEvidence,
  Summaries,
  PictureRow,
  Usage,
  outcomeColor,
  outcomeLabel,
  show,
  stable,
  summaryRows,
  when,
} from "./RunEvidence";
import { fieldsOf, useFileUrl, type Change, type Schema, type Act, type Json, type StudioProps, type Tab } from "./studio";
import { changeLabel } from "./TabSidebar";
import { mono, panel, quiet } from "./theme";

const line = { fontSize: 13, overflowWrap: "anywhere" } as const;

function Section({
  title,
  children,
  folded = false,
  count,
}: {
  title: string;
  children: ReactNode;
  folded?: boolean;
  count?: number;
}) {
  const [open, setOpen] = useState(!folded);
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.5 }}>
      <Button
        size="small"
        color="inherit"
        sx={{ alignSelf: "start" }}
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        startIcon={open ? <ExpandLess /> : <ExpandMore />}
      >
        {title}
        {count === undefined ? "" : " (" + count + ")"}
      </Button>
      {open && children}
    </Box>
  );
}

const Mono = ({ children }: { children: ReactNode }) => (
  <Typography sx={{ ...mono, whiteSpace: "pre-wrap", overflowWrap: "anywhere", color: "text.secondary" }}>
    {children}
  </Typography>
);

function Patch({ delta }: { delta: Schema["FileDelta"] }) {
  return (
    <Box>
      <Typography sx={line}>{`${delta.action} ${delta.path}`}</Typography>
      {delta.patch && <Mono>{delta.patch}</Mono>}
    </Box>
  );
}

function Request({ change, parent, open }: { change: Change; parent: Change | undefined; open: (id: string) => void }) {
  const submission = change.submission;
  const source = submission.source ?? {};
  const inputs = submission.inputs ?? {};
  const references: string[] = change.references ?? [];
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.5 }}>
      <Typography sx={line}>{`Kind: ${submission.kind ?? "?"}`}</Typography>
      <Typography sx={line}>
        {change.parent ? `Basis: ${change.parent}${parent ? ` · ${changeLabel(parent)}` : ""}` : "Basis: none (a root)"}
      </Typography>
      {references.length > 0 && (
        <Box>
          References{" "}
          {references.map((id) => (
            <Button key={id} size="small" onClick={() => open(id)}>
              {id}
            </Button>
          ))}
        </Box>
      )}
      {source.instruction !== undefined && (
        <Typography sx={{ ...line, whiteSpace: "pre-wrap" }}>{`Instruction: ${source.instruction}`}</Typography>
      )}
      {source.edits !== undefined && <Mono>{`Edits:\n${JSON.stringify(source.edits, null, 2)}`}</Mono>}
      {source.path !== undefined && <Typography sx={line}>{`Source: ${source.path}`}</Typography>}
      {submission.context && (
        <Typography sx={{ ...line, whiteSpace: "pre-wrap" }}>{`Context: ${submission.context}`}</Typography>
      )}
      {Object.keys(inputs).length > 0 && <Mono>{`Inputs: ${stable(inputs)}`}</Mono>}
      <Mono>{`Requested controls: ${stable(submission.controls ?? {})}`}</Mono>
      <Mono>{`Effective controls: ${stable(change.effective_controls ?? {})}`}</Mono>
      {submission.execution && (
        <Typography
          sx={line}
        >{`Execution: ${submission.execution.count} sample${submission.execution.count === 1 ? "" : "s"}, scoring ${typeof submission.execution.scoring === "string" ? submission.execution.scoring : "custom rubric"}`}</Typography>
      )}
      {submission.limits && Object.keys(submission.limits).length > 0 && (
        <Mono>{`Limits: ${stable(submission.limits)}`}</Mono>
      )}
    </Box>
  );
}

function Rubric({ rubric }: { rubric: Schema["DraftRubric"] | undefined }) {
  const questions = rubric?.questions ?? [];
  const summaries = rubric?.summaries ?? [];
  if (questions.length === 0 && summaries.length === 0)
    return <Typography sx={quiet}>No questions were asked.</Typography>;
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.25 }}>
      {questions.map((question) => (
        <Typography key={question.id} sx={line}>
          {`${question.text} — ${question.scope}, ${question.type}, ${question.method === "measure" ? `measured${question.measurement ? ` (${question.measurement})` : ""}` : "judged"}${question.unit ? `, ${question.unit}` : ""}`}
        </Typography>
      ))}
      {summaries.map((summary) => (
        <Typography
          key={summary.id}
          sx={quiet}
        >{`Summary ${summary.id}: ${summary.operation} of ${summary.question}${summary.predicate ? ` where ${summary.predicate.op} ${show(summary.predicate.value)}` : ""}`}</Typography>
      ))}
    </Box>
  );
}

/** Clicks on these act for themselves; only the rest of the card opens its details. */
const interactive = "a, button, input, textarea, select, label, summary, img, [role='button'], [role='group'], [role='menuitem']";

/** One change as an identifiable card in one of three states: compact, preview (its pictures) or detail (the whole record). */
export function EvidenceCard({ state, act, busy, saveDraft, change, tab, onExplore }: StudioProps & { onExplore?:()=>void; change: Change; tab: Tab }) {
  const fileUrl = useFileUrl();
  const [mode, setMode] = useState<"compact" | "preview" | "detail">();
  const [menu, setMenu] = useState<HTMLElement | null>(null);
  const [generating, setGenerating] = useState(false);
  const pictures = changePictures(change);
  const images = new Set(pictures.map((p) => p.path));
  const others = change.runs.flatMap((r) => r.outputs ?? []).filter((output) => !images.has(output.path));
  const defaults: Json = state.project?.defaults ?? {};
  const [count, setCount] = useState(
    String(change.submission?.execution?.count ?? defaults.count ?? defaults.samples ?? 1),
  );
  const [problem, setProblem] = useState<string | null>(null);
  const parent = change.parent ? state.changes.find((item) => item.id === change.parent) : undefined;
  const feed = useFeed(state.project?.activity_scope);
  const active = feed.items.filter((item) => belongs(item, change));
  const unavailable = feed.disconnected || feed.loam !== "live";
  const fallback = unavailable
    ? state.activity.filter(
        (item) =>
          !active.some((live) => live.id === item.id) &&
          (item.id === change.id ||
            change.runs.some((r) => r.id === item.id) ||
            change.observations.some((o) => o.id === item.id)),
      )
    : [];
  const failed = change.outcome === "failed";
  const completed = change.outcome === "completed";
  const hasArtifact = Boolean(change.artifact);
  const waiting = busy || tab.replying || Boolean(tab.pending);
  const workspaces = state.workspaces.filter((item) => item.parent === change.id && !item.published);
  // Editable copies retired when this change was published stay reachable here, apart from the immutable capture.
  const retired = state.workspaces.filter((item) => item.published === change.id);
  const single = singleRender(change);
  const parsed = single ? 1 : Number(count);
  const validCount = Number.isInteger(parsed) && parsed > 0;

  const perform: Act = async (...command) => {
    setProblem(null);
    try {
      await act(...command);
    } catch (error) {
      const fields = fieldsOf(error);
      setProblem(
        fields.length > 0
          ? fields.map((item) => `${item.field}: ${item.message}`).join("; ")
          : error instanceof Error
            ? error.message
            : String(error),
      );
    }
  };
  // At the tab's own tip a new change continues the branch; from any earlier card it forks. Retry and Fix name their card.
  const atTip = change.id === tab.tip;
  const draft = (kind: "instruction" | "edits" | "retry" | "fix") =>
    perform("draft", { tab: tab.id, kind, change: change.id });
  const last = tab.entries?.at(-1);
  const exploring = last && "search" in last && !last.adopted && !last.dismissed;
  const continuing = busy || (atTip && Boolean(tab.draft || waiting || exploring));

  const runs = change.runs;
  const latest = runs[0];
  const earlier = runs.slice(1);
  const title = changeLabel(change);
  const { diagnostics, cause, renderFailure } = failureEvidence(change);
  const rows = summaryRows(change.combined);
  const observation = change.observations[0];
  const incomplete = change.combined.some(entry => entry.coverage.missing > 0);
  const scoring =
    observation && observation.outcome !== "completed"
      ? "Scoring " + outcomeLabel(observation)
      : incomplete
        ? "Scoring incomplete"
        : change.combined.some((entry) => entry.coverage.available > 0)
          ? "Scored"
          : "Not scored";
  const samples = runs.flatMap((run) => run.samples ?? []);
  const completedSamples = samples.filter((sample) => sample.outcome === "completed").length;
  const failedSamples = samples.filter((sample) => sample.outcome === "failed").length;
  const requested = runs.reduce((sum, run) => sum + run.requested, 0);
  const delta =
    (change.summary !== title ? change.summary : null) ||
    change.diff
      ?.map((item) => {
        if (item.action !== "modify" || !item.patch) return item.action + " " + item.path;
        const lines = item.patch.split("\n", 40);
        const removed = lines
          .find((line) => /^-[^-]/.test(line))
          ?.slice(1)
          .trim();
        const added = lines
          .find((line) => /^\+[^+]/.test(line))
          ?.slice(1)
          .trim();
        return removed && added ? item.path + " · − " + removed + "   + " + added : "Modified " + item.path;
      })
      .join(", ");
  const activity = active.length > 0 || fallback.length > 0;
  // A newly accepted change may arrive before it is the tip. Explicit choices override both defaults.
  const visible = mode ? mode !== "compact" : activity || change.id === (tab.pending ?? tab.tip);
  const keepInspected = () => {
    if (visible && !mode) setMode("preview");
  };
  const earlierFiles = earlier.some(run => run.outputs.some(file => file.present));
  const corrections = change.corrections ?? [];
  const priorExecution = corrections.some(correction => correction.stage === "execution");
  const unknownStage = corrections.some(correction => !correction.stage);
  const readingStatus = latest ? "Render " + outcomeLabel(latest)
    : priorExecution ? "Execution failed before correction. No retained run."
    : unknownStage ? "No retained run. Earlier execution unknown."
    : "No render";
  const detail = mode === "detail";
  // What the operator still has to see without opening anything: a render or scoring that did not finish cleanly.
  const renderTrouble = latest ? latest.outcome !== "completed" : completed || priorExecution || unknownStage;
  const scoringTrouble = incomplete || (observation && observation.outcome !== "completed");
  const hasMeasurements = rows.length > 0 || !!parent;
  const canGenerate = completed && change.eligible;
  const awaitingComfyUI = renderBlock(state);
  const generateLabel = single ? "Render one sample" : latest ? "Generate more samples" : "Generate samples";
  const runCause = latest?.outcome === "failed"
    ? latest.diagnostics?.find((item): item is Schema["Diagnostic"] => "message" in item && !!item.message)
    : undefined;
  const reported = failed ? cause ?? runCause : runCause;
  const failure = reported ? diagnosticMessage(reported) : latest?.outcome === "failed" ? latest.limitation : null;
  const batchStage = failed && change.builder_batch && !renderFailure
    ? {
        none: "Builder submitted no edits.",
        submitted: "Builder submitted edits. Application unconfirmed.",
        rejected: "The latest edits were rejected.",
        applied: "The latest edits were applied.",
      }[change.builder_batch]
    : null;
  const branch = () => perform("open", { tip: change.id, from: tab.id });

  const open = (event: MouseEvent<HTMLElement>) => {
    const target = event.target;
    if (!(target instanceof Element) || !event.currentTarget.contains(target) || target.closest(interactive)) return;
    setMode("detail");
  };
  const generate = () => {
    setGenerating(false);
    void perform("execute", { change: change.id, count: parsed });
  };

  const recovery = (failed && tab.tip === change.id) || (failed && change.eligible) ? (
    <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap", alignItems: "center" }}>
      {failed && tab.tip === change.id && (
        <Button size="small" variant="outlined" disabled={continuing} onClick={() => draft("retry")}>
          Retry
        </Button>
      )}
      {tab.tip === change.id && <Typography sx={quiet}>
        Review the original request and overrides{" "}
        {change.parent ? `from basis ${change.parent}` : "without a parent"}.
      </Typography>}
      {failed && change.eligible && (
        <Button size="small" variant="outlined" disabled={continuing} onClick={() => draft("fix")}>
          Fix this
        </Button>
      )}
      {change.eligible && <Typography sx={quiet}>Describe a repair to the retained workflow.</Typography>}
    </Box>
  ) : null;

  const edits = canGenerate && (
    <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap", alignItems: "center" }}>
      <Button size="small" variant="outlined" disabled={continuing} onClick={() => draft("edits")}>
        {atTip ? "Exact edit" : "Branch with exact edit"}
      </Button>
      <Button
        size="small"
        variant="outlined"
        disabled={busy}
        onClick={() => perform("workspace", { tab: tab.id, change: change.id })}
      >
        {retired.length ? "Continue editing published workflow" : workspaces.length > 0 ? "New workspace" : "Edit in ComfyUI"}
      </Button>
    </Box>
  );

  const files = (
    <PictureRow
      pictures={pictures}
      others={others}
      compact={!visible}
      wrap={detail}
    />
  );

  return (
    <Box
      component="article"
      onFocusCapture={keepInspected}
      onClickCapture={keepInspected}
      onClick={open}
      aria-label={`Change ${change.id}`}
      sx={{
        ...panel,
        py: 1,
        px: 1.5,
        display: "flex",
        flexDirection: "column",
        gap: 0.75,
        cursor: detail ? "default" : "pointer",
      }}
    >
      <Box sx={{ display: "flex", alignItems: "center", gap: 0.5 }}>
        <IconButton
          size="small"
          onClick={() => setMode(visible ? "compact" : "preview")}
          aria-expanded={visible}
          aria-label={visible ? "Collapse" : "Expand"}
          edge="start"
        >
          {visible ? <ExpandMore /> : <ChevronRight />}
        </IconButton>
        <Typography
          component="h2"
          noWrap
          title={title}
          sx={{ flex: "0 1 auto", minWidth: 0, maxWidth: visible ? "75%" : "40%", typography: "subtitle2" }}
        >
          <ButtonBase
            aria-expanded={detail}
            onClick={() => setMode("detail")}
            sx={{ font: "inherit", textAlign: "left", maxWidth: "100%", display: "block", overflow: "hidden", textOverflow: "ellipsis" }}
          >
            {title}
          </ButtonBase>
        </Typography>
        <Box sx={{ flex: 1, minWidth: 0, ml: 0.5 }}>
          {!visible ? files : !detail && change.summary && change.summary !== title && <Typography noWrap title={change.summary} sx={quiet}>{change.summary}</Typography>}
        </Box>
        {detail && <Button color="inherit" size="small" onClick={() => setMode("preview")}>Less</Button>}
        {canGenerate && (
          <IconButton
            size="small"
            aria-label={`Actions for ${title}`}
            aria-haspopup="menu"
            aria-expanded={menu !== null}
            onClick={(event) => setMenu(event.currentTarget)}
            edge="end"
          >
            <MoreHoriz />
          </IconButton>
        )}
      </Box>
      <Menu anchorEl={menu} open={menu !== null} onClose={() => setMenu(null)}>
        <MenuItem disabled={busy || !canGenerate} onClick={() => {
          setMenu(null);
          setGenerating(true);
        }}>
          {generateLabel}
        </MenuItem>
        <MenuItem disabled={busy || !canGenerate} onClick={() => {
          setMenu(null);
          void branch();
        }}>
          Branch from here
        </MenuItem>
        {onExplore && change.eligible && <MenuItem disabled={busy} onClick={()=>{setMenu(null);onExplore()}}>Explore from here</MenuItem>}
      </Menu>
      <Dialog open={generating} onClose={() => setGenerating(false)} aria-labelledby={`generate-${change.id}`}>
        <DialogTitle id={`generate-${change.id}`}>{generateLabel}</DialogTitle>
        <DialogContent sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
          <Typography sx={quiet}>{title}</Typography>
          {single ? (
            <Typography>
              This workflow has no varying seeds, so only one distinct sample is possible.
              {latest && " A repeat may return a cached result with no new image."}{" "}
              For variations, make a new change with a seed set to Random or Increment.
            </Typography>
          ) : (
            <TextField
              size="small"
              type="number"
              label="Samples"
              value={count}
              onChange={(event) => setCount(event.target.value)}
              error={!validCount}
              slotProps={{ htmlInput: { min: 1, step: 1, "aria-label": "Execute count" } }}
              sx={{ width: 120, mt: 1 }}
            />
          )}
          {change.evaluation && (
            <Typography sx={quiet}>
              {`Scores ${change.evaluation.effective.questions?.length ?? 0} questions · ${change.evaluation.effective.summaries?.length ?? 0} summaries`}
            </Typography>
          )}
          {typeof defaults.trellis_request_seconds === "number" && (
            <Typography sx={quiet}>{defaults.trellis_request_seconds} s timeout</Typography>
          )}
          {awaitingComfyUI && <Typography variant="body2" role="status">{awaitingComfyUI}</Typography>}
          {change.evaluation?.warning && <Alert severity="warning">{change.evaluation.warning}</Alert>}
          {change.evaluation?.pending && <Typography>Review the first render under Add evaluations.</Typography>}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setGenerating(false)}>Cancel</Button>
          <Button
            variant="contained"
            disabled={
              busy || !!awaitingComfyUI || !canGenerate || !validCount ||
              Boolean(change.evaluation?.warning || change.evaluation?.pending)
            }
            onClick={generate}
          >
            Generate
          </Button>
        </DialogActions>
      </Dialog>
      {detail && delta && (
        <Typography title={delta} sx={{ ...quiet, overflowWrap: "anywhere" }}>
          {delta}
        </Typography>
      )}
      <Box sx={{ display: "flex", gap: 1, alignItems: "center", flexWrap: "wrap", "&:empty": { display: "none" } }}>
        {(detail || !canGenerate) && (
          <Chip
            size="small"
            variant="outlined"
            color={outcomeColor(change.outcome)}
            label={renderFailure ? "Execution failed" : completed && change.eligible ? "Workflow ready" : "Build " + outcomeLabel(change)}
          />
        )}
        {!completed && (change.artifact || change.artifact_present) && (
          <Typography variant="caption">{change.artifact_present ? "Artifact retained" : "Artifact missing"}</Typography>
        )}
        {batchStage && <Typography variant="caption">{batchStage}</Typography>}
        {(detail || renderTrouble) && !(latest?.outcome === "failed" && earlierFiles) && <Typography variant="caption">{readingStatus}</Typography>}
        {latest?.outcome === "failed" && earlierFiles && (
          <Typography variant="caption">Run {runs.length} failed. Earlier files are available.</Typography>
        )}
        {(detail ? !hasMeasurements : scoringTrouble) && <Typography variant="caption">{scoring}</Typography>}
        {failedSamples > 0 && (
          <Typography variant="caption" color="error">{`${failedSamples} ${failedSamples === 1 ? "sample" : "samples"} failed`}</Typography>
        )}
      </Box>
      {change.warnings?.map((warning) => <Alert key={warning} severity="warning">{warning}</Alert>)}
      {failure && !detail && (
        <Typography variant="body2" color="error" sx={{ overflowWrap: "anywhere" }}>
          {failure}
        </Typography>
      )}
      {detail && latest && (
        <Typography sx={quiet}>
          {runs.length} {runs.length === 1 ? "run" : "runs"} · {completedSamples}/{requested} samples completed
          {failedSamples ? " · " + failedSamples + " failed" : ""} ·{" "}
          {runs.reduce((sum, run) => sum + run.outputs.length, 0)} files
        </Typography>
      )}
      {[...active, ...fallback].map((entry, position) => (
        <Box key={`${entry.id}-${position}`} sx={{ display: "flex", alignItems: "center", gap: 1 }}>
          <Typography sx={{ ...line, flex: 1 }}>
            {[
              "source" in entry ? stale(feed, entry) && "Stale" : "Last inspection",
              entry.kind,
              entry.state,
              "source" in entry ? reading(entry) : entry.phase,
              entry.id,
            ]
              .filter(Boolean)
              .join(" · ")}
          </Typography>
          <Button size="small" color="warning" disabled={!entry.id} onClick={() => perform("stop", { id: entry.id })}>
            {`Stop ${entry.id ?? ""}`}
          </Button>
        </Box>
      ))}
      {active.length === 0 && !fallback.length && change.queued && (
        <Typography sx={quiet}>Queued: accepted but not yet started.</Typography>
      )}
      {active.length === 0 && !fallback.length && !change.outcome && !change.queued && !change.interrupted && (
        <Typography
          sx={quiet}
        >{`Unfinished record${change.phase ? ` — last reported: ${change.phase}` : ""}. Studio is not reporting it as running.`}</Typography>
      )}
      {recovery}
      {problem && (
        <Alert severity="error" onClose={() => setProblem(null)}>
          {problem}
        </Alert>
      )}
      {visible && !detail && files}
      {visible && retired.length > 0 && (
        <Typography sx={quiet}>
          Workspace retired · later saves have no effect. Open this card for supporting files.
        </Typography>
      )}

      {detail && (
        <Box
          sx={{
            display: "grid",
            gridTemplateColumns: "minmax(0, 1fr)",
            gap: 2,
            alignItems: "start",
            "@container center (min-width: 950px)": { gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1fr)" },
          }}
        >
          <Box sx={{ minWidth: 0 }}>
            {files}
            {pictures.some((p) => p.kind === "reference") && (
              <Typography sx={quiet}>Reference preview excluded from scoring</Typography>
            )}
          </Box>
          <Box sx={{ minWidth: 0, display: "flex", flexDirection: "column", gap: 0.75 }}>
            {edits}
            {diagnostics.length > 0 && (
              <Section title="Diagnostics" folded={!failed}>
                <Diagnostics items={diagnostics} />
              </Section>
            )}
            {completed && change.evaluation && (
              <Section
                key={stable([change.evaluation.effective, change.evaluation.observations, change.evaluation.pending])}
                title="Add evaluations"
                folded={!change.evaluation.pending}
              >
                <AddEvaluations
                  state={state}
                  act={act}
                  busy={busy}
                  saveDraft={saveDraft}
                  change={change}
                  tab={tab}
                  parent={parent}
                  idle={!tab.pending && !exploring && !activity && !change.queued}
                  branch={branch}
                />
              </Section>
            )}
            {hasMeasurements && (
              <Section title={scoringTrouble ? "Measurements · " + scoring : "Measurements"} folded count={rows.length}>
                {parent ? <Comparison parent={parent} change={change} /> : <Summaries results={change.combined} />}
              </Section>
            )}
            {hasArtifact && (
              <Button size="small" sx={{ alignSelf: "start" }} component="a" href={fileUrl(String(change.artifact))} download>
                Download workflow
              </Button>
            )}
            {retired.length > 0 && (
              <Section title="Supporting material" count={retired.length}>
                <Typography sx={quiet}>
                  The editable workflow and previews used to publish this change are kept here, separate from the
                  immutable capture. Later saves in the retired copy have no effect, and material that differs from the
                  capture stays on its original basis.
                </Typography>
                {retired.map((copy) => (
                  <Box key={copy.id} sx={{ display: "flex", flexDirection: "column", gap: 0.5 }}>
                    <Typography sx={{ ...line, ...mono }}>{copy.path}</Typography>
                    {copy.available ? (
                      <Button size="small" sx={{ alignSelf: "start" }} component="a" href={fileUrl(copy.path)} download>
                        Download retired workflow
                      </Button>
                    ) : (
                      <Typography sx={quiet}>The retired workflow file is no longer available.</Typography>
                    )}
                    {(copy.previews ?? []).length === 0 ? (
                      <Typography sx={quiet}>No previews were saved.</Typography>
                    ) : (
                      <PictureRow
                        pictures={workspacePictures(copy)}
                        label={`Retired previews of ${copy.id}`}
                        compact={false}
                      />
                    )}
                  </Box>
                ))}
              </Section>
            )}
            <Section title="Request" folded>
              <Typography sx={mono}>Change {change.id}</Typography>
              <Request change={change} parent={parent} open={(id) => void perform("open", { tip: id })} />
            </Section>
            {change.summary && (
              <Section title="Summary" folded>
                <Typography sx={{ ...line, whiteSpace: "pre-wrap" }}>{change.summary}</Typography>
              </Section>
            )}
            <Section title="Results" folded>
              {runs.length === 0 && <Typography sx={quiet}>No run was recorded for this change.</Typography>}
              {latest && <RunEvidence change={change} run={latest} />}
              {earlier.length > 0 && (
                <Section title="Earlier runs" folded count={earlier.length}>
                  <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
                    {earlier.map((item) => (
                      <RunEvidence key={item.id} change={change} run={item} />
                    ))}
                  </Box>
                </Section>
              )}
            </Section>
            <Section title="Rubric" folded>
              <Typography sx={quiet}>At construction</Typography>
              <Rubric rubric={change.rubric} />
              {change.evaluation && stable(change.evaluation.effective) !== stable(change.rubric) && (
                <>
                  <Typography sx={quiet}>For future work</Typography>
                  <Rubric rubric={change.evaluation.effective} />
                </>
              )}
            </Section>
            {(change.diff ?? []).length > 0 && (
              <Section title="Actual edit" folded count={change.diff?.length}>
                <Box sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
                  {change.diff?.map((delta: Schema["FileDelta"]) => (
                    <Patch key={delta.path} delta={delta} />
                  ))}
                </Box>
              </Section>
            )}
            {corrections.length > 0 && (
              <Section title="Corrections" folded count={corrections.length}>
                <Box sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
                  {corrections.map((correction) => (
                    <Box key={correction.number}>
                      <Typography
                        sx={line}
                      >{correctionLabel(correction)}</Typography>
                      {[correction.cause, ...correction.additional_causes ?? []].map((item, index) => (
                        <Typography key={index} variant="body2">{diagnosticMessage(item)}</Typography>
                      ))}
                      {(correction.diff ?? []).length === 0 && <Typography sx={quiet}>No edit.</Typography>}
                      {(correction.diff ?? []).map((delta: Schema["FileDelta"]) => (
                        <Patch key={delta.path} delta={delta} />
                      ))}
                    </Box>
                  ))}
                </Box>
              </Section>
            )}
            {change.observations.length > 0 && (
              <Section title="Observations" folded count={change.observations.length}>
                <Box sx={{ display: "flex", flexDirection: "column", gap: 0.5 }}>
                  {change.observations.map((observation) => (
                    <Typography key={observation.id} component="div" sx={line}>
                      {`${observation.id} · ${outcomeLabel(observation)} · ${(observation.answers ?? []).length} answer(s) for ${(observation.subjects ?? []).length} subject(s)${observation.source_run ? ` · from run ${observation.source_run}` : change.evaluation?.observations.includes(observation.id) ? " · approved extension" : " · independent observation"} · ${when(observation.accepted_at)}`}
                      <Diagnostics items={observation.diagnostics} />
                      <Usage items={observation.usage} />
                    </Typography>
                  ))}
                </Box>
              </Section>
            )}
            <Typography sx={quiet}>
              {[
                `Adapter ${change.adapter?.name ?? "?"} ${change.adapter?.revision ?? ""}`,
                change.accepted_at && `accepted ${when(change.accepted_at)}`,
                change.ended_at && `ended ${when(change.ended_at)}`,
              ]
                .filter(Boolean)
                .join(" · ")}
            </Typography>
            <Usage items={change.usage} />
          </Box>
        </Box>
      )}
    </Box>
  );
}
