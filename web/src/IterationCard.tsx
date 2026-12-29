import { Box, Button, Typography } from "@mui/material";
import { useState } from "react";
import { CardActions } from "./CardActions";
import { Disclosure } from "./Disclosure";
import { failureKind, failureMessage } from "./api/failureMessage";
import { fileOutcome, type ExplorationDocument, type HistoryItem, type IterationDocument } from "./queries";
import { RunningBar } from "./RunningBar";
import { mono, panel } from "./theme";

type Run = IterationDocument["runs"][number];
type Reduction = NonNullable<IterationDocument["combined"]>[number];
type Assessment = NonNullable<IterationDocument["assessments"]>[number];
type Question = IterationDocument["questions"][number];

const line = { fontSize: 13, overflowWrap: "anywhere" } as const;
const stack = { display: "flex", flexDirection: "column", gap: 0.5 } as const;
const title = { flex: 1, fontSize: 15, fontWeight: 600, overflowWrap: "anywhere" } as const;

/** One item of a branch's history as one card; what each says is what Optimus's document says, with nothing computed. */
export function HistoryCard({ item }: { item: HistoryItem }) {
  if (item.kind === "exploration") return <ExplorationCard exploration={item} />;
  return <IterationCard iteration={item} />;
}

/** An exploration: its goal and how it stands, then its tries as cards. Once a result is chosen it collapses to the goal and the choice; opening it brings back everything it showed before. */
function ExplorationCard({ exploration }: { exploration: ExplorationDocument }) {
  const name = `Exploration ${exploration.id}`;
  const applied = exploration.selected !== null;
  const details = <ExplorationDetails exploration={exploration} />;
  return (
    <Box component="article" aria-label={name} sx={panel}>
      <Typography component="h2" sx={{ ...title, mb: 1 }}>
        {name}
      </Typography>
      <Box sx={stack}>
        <Typography sx={{ ...line, whiteSpace: "pre-wrap" }}>{`Goal: ${exploration.goal}`}</Typography>
        {applied ? <Typography sx={line}>{`Chosen: ${exploration.selected}`}</Typography> : details}
      </Box>
      <CardActions item={exploration} />
      <Disclosure key={exploration.selected ?? "open"} label={`Tries (${exploration.tries.length})`} defaultOpen={!applied}>
        <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
          {applied && <Box sx={stack}>{details}</Box>}
          {exploration.tries.map((member) => (
            <IterationCard key={member.id} iteration={member} />
          ))}
        </Box>
      </Disclosure>
    </Box>
  );
}

/** What an exploration records besides its goal: scope, budget, state, controls, conditions, how it ended, its target and assessments. */
function ExplorationDetails({ exploration }: { exploration: ExplorationDocument }) {
  return (
    <>
      <Typography sx={{ ...line, whiteSpace: "pre-wrap" }}>{`Scope: ${exploration.scope}`}</Typography>
      <Typography sx={line}>{`Budget: ${exploration.max_tries} tries`}</Typography>
      <Typography sx={line}>{`State: ${exploration.state}`}</Typography>
      <Typography sx={line}>{`Phase: ${exploration.phase}`}</Typography>
      {exploration.source && <Typography sx={line}>{`Source: ${exploration.source}`}</Typography>}
      {exploration.start && <Typography sx={line}>{`Start: ${exploration.start}`}</Typography>}
      {exploration.reference && <Typography sx={line}>{`Reference: ${exploration.reference}`}</Typography>}
      {exploration.first_idea && <Typography sx={{ ...line, whiteSpace: "pre-wrap" }}>{`First idea: ${exploration.first_idea}`}</Typography>}
      {exploration.objective && <Typography sx={line}>{`Objective: ${exploration.objective.sense} ${exploration.objective.summary_id}`}</Typography>}
      <Entries label="Control" entries={exploration.controls} />
      {exploration.conditions?.map((condition, position) => (
        <Typography key={position} sx={line}>{`Condition: ${conditionText(condition)}`}</Typography>
      ))}
      {exploration.stop_reason && <Typography sx={line}>{`Stop reason: ${exploration.stop_reason}`}</Typography>}
      {exploration.target && <Typography sx={line}>{`Target: ${exploration.target}`}</Typography>}
      {exploration.error && <Typography sx={line}>{`Cause: ${exploration.error}`}</Typography>}
      <Assessments assessments={exploration.assessments} />
      {exploration.baseline && (
        <Box sx={{ mt: 0.5 }}>
          <Typography sx={{ ...line, fontWeight: 600 }}>Baseline</Typography>
          <RunRegion run={exploration.baseline} itemId={exploration.id} questions={exploration.questions} />
        </Box>
      )}
    </>
  );
}

/** A condition as the contract carries it: a mechanical one's summary, comparator, threshold and relative kind; an interpretive one's text and reference. */
const COMPARATOR_TEXT: Record<string, string> = { lt: "<", le: "≤", gt: ">", ge: "≥", eq: "=", ne: "≠" };
const RELATIVE_TEXT: Record<string, string> = {
  difference: "difference from the starting value",
  fractional_reduction: "fractional reduction from the starting value",
  fractional_increase: "fractional increase over the starting value",
};

const conditionText = (condition: Assessment["condition"]) =>
  condition.type === "interpretive"
    ? `${condition.text}${condition.reference ? ` (reference ${condition.reference})` : ""}`
    : `${condition.relative ? `${RELATIVE_TEXT[condition.relative] ?? condition.relative} of ` : ""}${condition.summary_id} ${COMPARATOR_TEXT[condition.comparator] ?? condition.comparator} ${condition.threshold}`;

function Assessments({ assessments }: { assessments: Assessment[] | undefined }) {
  if (!assessments || assessments.length === 0) return null;
  return (
    <>
      {assessments.map((assessment, position) => (
        <Typography key={position} sx={line}>{`${conditionText(assessment.condition)}: ${assessment.status} (${assessment.reason})`}</Typography>
      ))}
    </>
  );
}

/** One iteration: named by its request, then its state, phase, edit, runs and lesson. */
function IterationCard({ iteration }: { iteration: IterationDocument }) {
  const name = iteration.request?.split("\n", 1)[0]?.trim() || `Iteration ${iteration.id}`;
  return (
    <Box component="article" aria-label={name} sx={panel}>
      <Box sx={{ display: "flex", alignItems: "baseline", gap: 1, mb: 1.5 }}>
        <Typography component="h2" sx={title}>
          {name}
        </Typography>
        <Typography sx={{ ...mono, color: "text.secondary" }}>{iteration.id}</Typography>
      </Box>
      {iteration.state === "running" && <RunningBar startedAt={iteration.started_at} />}
      <Box sx={stack}>
        <Typography sx={line}>{`State: ${iteration.state}`}</Typography>
        <Typography sx={line}>{`Phase: ${iteration.phase}`}</Typography>
        {iteration.request && <Typography sx={{ ...line, whiteSpace: "pre-wrap" }}>{`Request: ${iteration.request}`}</Typography>}
        {iteration.previous && <Typography sx={line}>{`Basis: ${iteration.previous}`}</Typography>}
        {iteration.context && <Typography sx={{ ...line, whiteSpace: "pre-wrap" }}>{`Context: ${iteration.context}`}</Typography>}
        <Inputs inputs={iteration.inputs} />
        <Entries label="Control" entries={iteration.controls} />
        {iteration.reason && <Typography sx={line}>{`Reason: ${iteration.reason}`}</Typography>}
        {iteration.error && <Typography sx={line}>{`Cause: ${iteration.error}`}</Typography>}
        {iteration.change && (
          <>
            {iteration.change.summary && <Typography sx={line}>{`Edit: ${iteration.change.summary}`}</Typography>}
            {iteration.change.diff && (
              <Box component="pre" sx={{ ...mono, m: 0, whiteSpace: "pre-wrap", overflowWrap: "anywhere", color: "text.secondary", maxHeight: 360, overflow: "auto" }}>
                {iteration.change.diff}
              </Box>
            )}
          </>
        )}
        {iteration.repairs.map((repair, position) => (
          <Typography key={position} sx={line}>{`Repair ${position + 1}: ${repair}`}</Typography>
        ))}
        {iteration.artifact && <Typography sx={line}>{`Workflow: ${iteration.artifact}`}</Typography>}
        {iteration.artifact && <WorkflowDownload iteration={iteration} artifact={iteration.artifact} />}
        <Assessments assessments={iteration.assessments} />
        {iteration.questions.map((question) => (
          <Typography key={question.question_id} sx={line}>{`Question ${question.question_id}: ${question.text}`}</Typography>
        ))}
        {iteration.summaries?.map((summary) => (
          <Typography key={summary.summary_id} sx={line}>{`Summary ${summary.summary_id}: ${summary.operation} of ${summary.question_id}${summary.predicate ? ` (${summary.predicate.comparator} ${summary.predicate.threshold})` : ""}`}</Typography>
        ))}
      </Box>
      {iteration.runs.map((run) => (
        <RunRegion key={run.id} run={run} itemId={iteration.id} questions={iteration.questions} />
      ))}
      {iteration.combined && iteration.combined.length > 0 && (
        <Box component="section" aria-label="Combined" sx={{ mt: 1.5, ...stack }}>
          {iteration.combined.map((summary) => (
            <Typography key={summary.summary_id} sx={line}>{summaryLine(summary)}</Typography>
          ))}
        </Box>
      )}
      {iteration.lesson && <Typography sx={{ ...line, mt: 1.5 }}>{`Lesson: ${iteration.lesson}`}</Typography>}
      <CardActions item={iteration} />
    </Box>
  );
}

const safeName = (part: string) => part.replace(/[^A-Za-z0-9._-]/g, "").replace(/^\.+/, "");

/** Saves the iteration's workflow file as the studio's file route serves it; a failed request shows its reason beside the control and leaves the card as it was. */
function WorkflowDownload({ iteration, artifact }: { iteration: IterationDocument; artifact: string }) {
  const [pending, setPending] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const download = async () => {
    setPending(true);
    setFailure(null);
    try {
      const response = await fetch(fileUrl(iteration.id, artifact));
      if (!response.ok) {
        const body: unknown = await response.json().catch(() => null);
        setFailure(failureKind(body) === "output_not_found" ? "The workflow file is missing or is not a file." : failureMessage(body, "The workflow could not be downloaded."));
        return;
      }
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = `${safeName(iteration.branch)}-${safeName(iteration.id)}.json`;
      link.click();
      URL.revokeObjectURL(url);
    } catch {
      setFailure("The workflow could not be downloaded.");
    } finally {
      setPending(false);
    }
  };
  return (
    <Box sx={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 1 }}>
      <Button
        size="small"
        variant="outlined"
        disabled={pending}
        onClick={() => void download()}
        title="Opening shows nodes and links. It does not reproduce seeds or realized sample settings, or resolve missing node packs or models."
      >
        Download workflow
      </Button>
      <Typography sx={{ ...line, color: "text.secondary" }}>Open the downloaded file in ComfyUI (Workflow › Open) or drop it onto the canvas to edit it. Your project is unchanged.</Typography>
      {failure && <Typography role="alert" sx={line}>{failure}</Typography>}
    </Box>
  );
}

const recorded = (value: unknown) => (typeof value === "string" ? value : JSON.stringify(value));

/** An iteration's inputs: a path on one line, an ordered list of paths one line each in the order given. */
function Inputs({ inputs }: { inputs: Record<string, unknown> | undefined }) {
  return (
    <>
      {Object.entries(inputs ?? {}).flatMap(([key, value]) =>
        (Array.isArray(value) ? value : [value]).map((path, position) => (
          <Typography key={`${key}\n${position}`} sx={line}>{`Input ${key}: ${recorded(path)}`}</Typography>
        )),
      )}
    </>
  );
}

/** A mapping the document carries, each entry as supplied. */
function Entries({ label, entries }: { label: string; entries: Record<string, unknown> | undefined }) {
  return (
    <>
      {Object.entries(entries ?? {}).map(([key, value]) => (
        <Typography key={key} sx={line}>{`${label} ${key}: ${recorded(value)}`}</Typography>
      ))}
    </>
  );
}

const summaryLine = (summary: Reduction) =>
  `${summary.summary_id}: ${summary.value === null ? "no value" : summary.value} (${summary.available} of ${summary.total} available, ${summary.missing} missing)`;

/** What the studio serves a file under: the item it belongs to and the absolute path Optimus named. */
const fileUrl = (itemId: string, path: string) => `/api/project/items/${encodeURIComponent(itemId)}/file?${new URLSearchParams({ path })}`;

const filePath = (run: Run, file: string) => (file.startsWith("/") ? file : `${run.output_dir.replace(/\/$/, "")}/${file}`);

type Awaiting = { question: Question; key: string; subject: string | null };

/** One run: what was asked and made, each sample, its files, every answer as recorded and the run's own summaries. */
export function RunRegion({ run, itemId, questions }: { run: Run; itemId: string; questions: Question[] }) {
  const files = run.samples.flatMap((sample) => sample.files);
  const text = new Map(questions.map((question) => [question.question_id, question]));
  const answered = new Set(run.answers.map((answer) => `${answer.question}\n${answer.file ?? ""}\n${answer.sample ?? ""}`));
  const unanswered = (question: Question, file: string, sample: number | null) => !answered.has(`${question.question_id}\n${file}\n${sample ?? ""}`);
  /** Each question's subjects that have no answer yet: a file for an output question, a sample for a sample question, the run itself for an execution question. */
  const awaited = questions.flatMap((question): Awaiting[] => {
    switch (question.subject_scope) {
      case "output":
        return files.filter((file) => unanswered(question, file, null)).map((file) => ({ question, key: file, subject: file }));
      case "sample":
        return run.samples.filter((sample) => unanswered(question, "", sample.number)).map((sample) => ({ question, key: `sample ${sample.number}`, subject: `Sample ${sample.number}` }));
      case "execution":
        return unanswered(question, "", null) ? [{ question, key: "execution", subject: null }] : [];
      default:
        return [];
    }
  });
  return (
    <Box component="section" aria-label={`Run ${run.id}`} sx={{ mt: 1.5, pl: 1.5, borderLeft: "2px solid #2A2E35", ...stack }}>
      <Typography sx={line}>{`Run state: ${run.state}`}</Typography>
      <Typography sx={line}>{`Run phase: ${run.phase}`}</Typography>
      <Typography sx={line}>{`Requested ${run.requested} · Realized ${run.realized} · Files ${run.file_count}`}</Typography>
      {run.samples.map((sample) => (
        <Typography key={sample.number} sx={line}>
          {sample.error ? `Sample ${sample.number} failed: ${sample.error}` : `Sample ${sample.number}: ${sample.files.join(", ")}`}
        </Typography>
      ))}
      {run.samples.map((sample) => (
        <Entries key={sample.number} label={`Sample ${sample.number} setting`} entries={sample.settings} />
      ))}
      {run.error && <Typography sx={line}>{`Run error: ${run.error}`}</Typography>}
      {run.limitation && <Typography sx={line}>{`Limitation: ${run.limitation}`}</Typography>}
      {files.map((file) => (
        <OutputFile key={file} file={file} src={fileUrl(itemId, filePath(run, file))} />
      ))}
      {run.answers.map((answer, position) => {
        const question = text.get(answer.question);
        const subject = answer.file ?? (answer.sample ? `Sample ${answer.sample}` : null);
        const value = "unavailable" in answer ? `Unavailable (${answer.unavailable})` : answerValue(answer.value, question?.units);
        return (
          <Typography key={position} sx={line}>
            {`${subject ? `${subject} · ` : ""}${question?.text ?? answer.question}: ${value}${answer.note ? ` (${answer.note})` : ""}`}
          </Typography>
        );
      })}
      {awaited.map(({ question, key, subject }) => (
        <Typography key={`${question.question_id}\n${key}`} sx={line}>{`${subject ? `${subject} · ` : ""}${question.text}: ${run.state === "running" ? "Pending" : "No answer recorded"}`}</Typography>
      ))}
      {run.summaries.map((summary) => (
        <Typography key={summary.summary_id} sx={line}>{summaryLine(summary)}</Typography>
      ))}
    </Box>
  );
}

/** A value as recorded, so 0 stays 0; a number carries its question's units. */
function answerValue(value: boolean | number | string, units: string | null | undefined): string {
  if (value === true) return "Yes";
  if (value === false) return "No";
  if (value === "") return "Empty answer";
  return typeof value === "number" && units ? `${value} ${units}` : String(value);
}

/** A file's image, or once it fails to load, what the file route says of it: missing, or could not be loaded. An outcome belongs to the path it was observed for; the other files stay. */
function OutputFile({ file, src }: { file: string; src: string }) {
  const [seen, setSeen] = useState<{ src: string; outcome: "missing" | "failed" } | null>(null);
  if (seen?.src === src) return <Typography sx={line}>{`${file} ${seen.outcome === "missing" ? "is missing" : "could not be loaded"}`}</Typography>;
  const failed = () => void fileOutcome(src).then((outcome) => setSeen({ src, outcome }));
  return <Box component="img" src={src} alt={file} onError={failed} sx={{ maxWidth: "100%", maxHeight: 360, objectFit: "contain", alignSelf: "flex-start" }} />;
}
