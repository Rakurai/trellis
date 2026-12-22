import { Box, CircularProgress, Typography } from "@mui/material";
import { FailureAlert, FailureBlock } from "./FailureBlock";
import { Part } from "./Part";
import { type RecordDetail, useRecordDetail } from "./queries";
import { mono } from "./theme";

const block = { ...mono, m: 0, whiteSpace: "pre-wrap", overflowWrap: "anywhere", color: "text.secondary", maxHeight: 360, overflow: "auto" } as const;

const summaryLine = (summary: RecordDetail["summaries"][number]) =>
  `${summary.summary_id}: ${summary.value === null || summary.value === undefined ? "no value" : String(summary.value)} (${summary.available ?? 0} of ${summary.total ?? 0} available, ${summary.missing ?? 0} missing)`;

/** One recorded answer as the operator reads it; a value is shown as recorded, so 0 stays 0. */
function answerText(observation: RecordDetail["observations"][number]): string {
  if (observation.availability !== "available") return `Unavailable (${observation.reason ?? observation.availability})`;
  const { value } = observation;
  if (value === true) return "Yes";
  if (value === false) return "No";
  if (value === "") return "Empty answer";
  return typeof value === "string" ? value : JSON.stringify(value);
}

/** An output's image from the studio's URL, or the state Optimus reported for it, as recorded. */
function OutputImage({ output }: { output: RecordDetail["outputs"][number] }) {
  const { image } = output;
  if (image.status === "available") {
    return <Box component="img" src={image.url} alt={`Output ${output.output_id}`} sx={{ maxWidth: "100%", maxHeight: 360, objectFit: "contain", alignSelf: "flex-start" }} />;
  }
  if (image.status === "unavailable") return <Typography sx={{ fontSize: 13 }}>{`Image unavailable: ${image.outcome}`}</Typography>;
  return (
    <Box>
      <Typography sx={{ fontSize: 13 }}>Image not resolved.</Typography>
      <FailureBlock message={image.message} optimus={image.optimus} />
    </Box>
  );
}

/** Request, hypothesis, intervention, every answer, summaries, lesson, the difference and the rubric, read when the details open. */
export function Details({ commit }: { commit: string }) {
  const detail = useRecordDetail(commit);
  if (detail.isPending) return <CircularProgress size={18} aria-label="Loading details" />;
  if (detail.isError) return <FailureAlert error={detail.error} />;
  const record = detail.data;
  const questions = new Map((record.rubric?.questions ?? []).map((question) => [question.question_id, question.text ?? question.question_id]));
  const observationLine = (observation: RecordDetail["observations"][number]) => {
    const text = questions.get(observation.question_id) ?? observation.question_id;
    const output = observation.subject.output_id;
    return `${text}${typeof output === "string" ? ` · ${output}` : ""}: ${answerText(observation)}`;
  };
  const outputIds = new Set(record.outputs.map((output) => output.output_id));
  const general = record.observations.filter((observation) => !outputIds.has(observation.subject.output_id as string));
  const request = record.request;
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
      {(request?.instruction || request?.context) && (
        <Part name="Request">
          <Box>
            {request.instruction && <Typography sx={{ fontSize: 13, whiteSpace: "pre-wrap" }}>{request.instruction}</Typography>}
            {request.context && <Typography sx={{ fontSize: 13, whiteSpace: "pre-wrap" }}>{request.context}</Typography>}
          </Box>
        </Part>
      )}
      {record.hypothesis && <Part name="Hypothesis"><Typography sx={{ fontSize: 13 }}>{record.hypothesis}</Typography></Part>}
      {record.intervention && <Part name="Intervention"><Typography sx={{ fontSize: 13 }}>{record.intervention}</Typography></Part>}
      {record.outputs.map((output) => {
        const own = record.observations.filter((observation) => observation.subject.output_id === output.output_id);
        return (
          <Part key={output.output_id} name={`Output ${output.output_id}`}>
            <OutputImage output={output} />
            {own.length === 0 && <Typography sx={{ fontSize: 13 }}>No observations.</Typography>}
            {own.map((observation, position) => <Typography key={position} sx={{ fontSize: 13 }}>{observationLine(observation)}</Typography>)}
          </Part>
        );
      })}
      {general.length > 0 && (
        <Part name="Observations">
          {general.map((observation, position) => <Typography key={position} sx={{ fontSize: 13 }}>{observationLine(observation)}</Typography>)}
        </Part>
      )}
      {record.summaries.length > 0 && (
        <Part name="Summaries">
          {record.summaries.map((summary) => <Typography key={summary.summary_id} sx={{ fontSize: 13 }}>{summaryLine(summary)}</Typography>)}
        </Part>
      )}
      {record.lesson ? (
        <Part name="Lesson"><Typography sx={{ fontSize: 13 }}>{record.lesson}</Typography></Part>
      ) : (
        record.lesson_absent_reason && <Typography sx={{ fontSize: 13 }}>{`No lesson: ${record.lesson_absent_reason}`}</Typography>
      )}
      {record.diff?.patch && <Part name="Workflow difference"><Box component="pre" sx={block}>{record.diff.patch}</Box></Part>}
      {record.rubric && record.rubric.questions.length > 0 && (
        <Part name="Rubric">
          {record.rubric.questions.map((question) => <Typography key={question.question_id} sx={{ fontSize: 13 }}>{question.text ?? question.question_id}</Typography>)}
        </Part>
      )}
    </Box>
  );
}
