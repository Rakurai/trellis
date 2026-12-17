import { Alert, Box, Button, CircularProgress, Link, Typography } from "@mui/material";
import { Link as RouterLink, useNavigate, useParams } from "react-router-dom";
import { AcceptanceRegion } from "./AcceptanceRegion";
import { type AttemptView, type SlotDownload, useAttempt, useDownloads } from "./attempts";
import { useMakeFork } from "./forkQueries";

/** The retained result of one attempt, reopened from its stable /results/:attemptId address, hosted in the workspace region. */
export function ResultView() {
  const { attemptId = null } = useParams();
  const attempt = useAttempt(attemptId);

  return (
    <Box sx={{ p: 3 }}>
      <Link component={RouterLink} to="/integration" sx={{ fontSize: 13 }}>
        Back to Integration
      </Link>
      {attempt.isPending && <CircularProgress aria-label="Loading result" sx={{ display: "block", mt: 3 }} />}
      {attempt.isError && (
        <Alert severity="error" sx={{ mt: 2 }}>
          {attempt.error.message}
        </Alert>
      )}
      {attempt.data && <Attempt attempt={attempt.data} />}
    </Box>
  );
}

export const VERDICT_WORDS = { passed: "Passed", failed: "Failed", unverified: "Unverified" } as const;

/** "Output 2" for a per-output slot id such as output-2, "All outputs" for an aggregate check. */
export function scopeLabel(slotId: string | null): string {
  return slotId === null ? "All outputs" : `Output ${slotId.replace(/^output-/, "")}`;
}

type ResultView = NonNullable<AttemptView["result"]>;

/** The words that explain a slot that did not simply score well; null for a scored slot with no failed check. */
function explainSlot(slot: ResultView["slots"][number], verdicts: ResultView["verdicts"]): string | null {
  switch (slot.status) {
    case "missing":
      return "Missing. The engine produced no output for this slot.";
    case "render_failed":
      return "Render failed. The engine could not render this output.";
    case "evaluation_failed_with_image":
      return "Evaluation failed. The image was rendered but could not be scored.";
    case "evaluation_failed_without_image":
      return "Evaluation failed. The output could not be scored and no image was kept.";
    case "scored":
      return verdicts.some((check) => check.slot_id === slot.slot_id && check.verdict === "failed")
        ? "Low score. A check failed for this output."
        : null;
  }
}

/** What a result with no verdict says about its evidence; a measured or unrecorded result judged its checks and has none. */
const NO_VERDICT_STATEMENTS = {
  placeholder:
    "Placeholder evidence. These scores come from a placeholder scorer, so the checks were not a judgment of the image.",
  unjudged:
    "Unjudged evidence. The evaluator kept the images but scored none of them, so no check was judged. This is not a failed check.",
  unfamiliar:
    "Unfamiliar evaluator. Its scores are shown, but their scale is unknown, so no check was judged.",
} as const;

/** The statement for evidence that leaves every check unverified, or null when the checks were judged; every kind is handled. */
function noVerdictStatement(evidence: ResultView["evidence"]): string | null {
  switch (evidence.kind) {
    case "placeholder":
    case "unjudged":
    case "unfamiliar":
      return NO_VERDICT_STATEMENTS[evidence.kind];
    case "measured":
    case "unrecorded":
      return null;
  }
}

/** Where in the Integration conversation the attempt came from, in words. */
export function positionWords(position: AttemptView["conversation_position"]): string {
  switch (position.kind) {
    case "at_revision":
      return `Conversation position: after ${position.revision} ${position.revision === 1 ? "record" : "records"} of the Integration conversation`;
    case "empty":
      return "Conversation position: the start, before any message was sent";
    case "unknown":
      return "Conversation position: not recorded";
  }
}

/** Branch from here, offered only when the studio says the result can be forked. A failure is shown in its words and the same action can be retried. */
function BranchFromHere({ attemptId }: { attemptId: string }) {
  const navigate = useNavigate();
  const fork = useMakeFork(attemptId, (made) => void navigate(made.link));
  return (
    <Box sx={{ mb: 2 }}>
      <Button variant="outlined" disabled={fork.isPending || fork.isSuccess} onClick={() => fork.mutate()}>
        Branch from here
      </Button>
      {fork.isError && (
        <Alert severity="error" sx={{ mt: 1 }}>
          {fork.error.message}
        </Alert>
      )}
    </Box>
  );
}

/** The way to save one output: a plain link the browser follows on the operator's click, or in words why there is none. */
function DownloadOffer({ index, download }: { index: number; download: SlotDownload | undefined }) {
  if (download === undefined) return null;
  if (download.kind === "unavailable") return <Typography sx={{ fontSize: 13 }}>Download unavailable</Typography>;
  return (
    <Link
      href={download.url}
      download={download.filename}
      sx={{ display: "inline-block", fontSize: 13, py: 0.5, overflowWrap: "anywhere" }}
    >
      {`Download Output ${index}`}
    </Link>
  );
}

function Attempt({ attempt }: { attempt: AttemptView }) {
  const { result, progress } = attempt;
  const downloads = useDownloads(attempt.attempt_id, result !== null && attempt.state !== "running");
  const noVerdict = result === null ? null : noVerdictStatement(result.evidence);
  return (
    <Box component="section" aria-label="Result" sx={{ mt: 2 }}>
      <Typography component="h1" sx={{ fontSize: 16, fontWeight: 600, mb: 1 }}>
        Result
      </Typography>
      <Typography sx={{ fontSize: 13, mb: 1 }}>{positionWords(attempt.conversation_position)}</Typography>
      {attempt.can_fork && <BranchFromHere attemptId={attempt.attempt_id} />}
      {attempt.state === "running" && <Typography sx={{ fontSize: 13 }}>Running</Typography>}
      {attempt.state === "interrupted" && (
        <Box sx={{ mb: 2 }}>
          <Typography sx={{ fontSize: 13, fontWeight: 600 }}>
            Interrupted. The render engine stopped before it reported a result.
          </Typography>
          <Typography sx={{ fontSize: 13 }}>
            Outputs it finished are kept and every other output is shown as missing. Trellis did not start it again.
          </Typography>
        </Box>
      )}
      {attempt.explanation && (
        <Typography sx={{ fontSize: 13, mb: 2 }}>{attempt.explanation.text}</Typography>
      )}
      {progress && (
        <Typography sx={{ fontSize: 13 }}>
          {progress.completed} of {progress.total} outputs
        </Typography>
      )}
      {result && (
        <>
          <Box component="section" aria-label="Qualification" sx={{ mb: 2 }}>
            <Typography component="h2" sx={{ fontSize: 14, fontWeight: 600 }}>
              {noVerdict !== null ? "No verdict" : result.qualification.qualifies ? "All required checks passed" : "Not every required check passed"}
            </Typography>
            {noVerdict !== null && <Typography sx={{ fontSize: 13 }}>{noVerdict}</Typography>}
            {attempt.state === "interrupted" && (
              <Typography sx={{ fontSize: 13 }}>
                This run was interrupted. The verdict uses only the outputs it finished.
              </Typography>
            )}
            {result.qualification.reasons.length > 0 && (
              <Box component="ul" sx={{ m: 0, pl: 2 }}>
                {result.qualification.reasons.map((reason) => (
                  <Typography component="li" key={`${reason.check_id}/${reason.slot_id}`} sx={{ fontSize: 13 }}>
                    {reason.label}, {scopeLabel(reason.slot_id)}: {reason.cause === "failed" ? "failed" : "missing evidence"}
                  </Typography>
                ))}
              </Box>
            )}
            <Typography sx={{ fontSize: 13 }}>Evaluation version {result.evaluation_version}</Typography>
          </Box>
          <Box component="section" aria-label="Checks" sx={{ mb: 2 }}>
            <Typography component="h2" sx={{ fontSize: 14, fontWeight: 600 }}>
              Checks
            </Typography>
            <Box component="ul" sx={{ m: 0, pl: 2 }}>
              {result.verdicts.map((check) => (
                <Typography component="li" key={`${check.check_id}/${check.slot_id}`} sx={{ fontSize: 13 }}>
                  {check.label}, {check.kind}, {scopeLabel(check.slot_id)}: {VERDICT_WORDS[check.verdict]}
                </Typography>
              ))}
            </Box>
          </Box>
          {attempt.state === "complete" && result.slots.every((slot) => slot.status === "missing") && (
            <Typography sx={{ fontSize: 13, mb: 2 }}>The run ended without producing any usable output.</Typography>
          )}
          <Box sx={{ display: "flex", flexWrap: "wrap", gap: 2 }}>
            {result.slots.map((slot) => {
              const explanation = explainSlot(slot, result.verdicts);
              return (
                <Box component="figure" aria-label={`Output ${slot.index}`} key={slot.slot_id} sx={{ m: 0, width: 280, maxWidth: "100%" }}>
                  {"image" in slot && slot.image.kind === "available" && (
                    <Box
                      component="img"
                      src={slot.image.url}
                      alt={`Output ${slot.index}`}
                      sx={{ width: "100%", borderRadius: "8px", display: "block" }}
                    />
                  )}
                  {"image" in slot && slot.image.kind === "unavailable" && (
                    <Typography sx={{ fontSize: 13, p: 2, border: "1px dashed", borderRadius: "8px" }}>
                      Image unavailable
                    </Typography>
                  )}
                  <Box component="figcaption" sx={{ mt: 1 }}>
                    {explanation && <Typography sx={{ fontSize: 13, fontWeight: 600 }}>{explanation}</Typography>}
                    <DownloadOffer index={slot.index} download={downloads?.get(slot.slot_id)} />
                    {result.evidence.kind === "placeholder" && slot.status === "scored" && (
                      <Typography sx={{ fontSize: 13, fontWeight: 600 }}>Placeholder evidence</Typography>
                    )}
                    <Box component="ul" sx={{ m: 0, p: 0, listStyle: "none" }}>
                      {Object.entries(slot.status === "scored" ? slot.scores : {}).map(([axis, value]) => (
                        <Typography component="li" key={axis} sx={{ fontSize: 13 }}>
                          {axis}: {value}
                        </Typography>
                      ))}
                    </Box>
                  </Box>
                </Box>
              );
            })}
          </Box>
        </>
      )}
      <AcceptanceRegion attemptId={attempt.attempt_id} state={attempt.state} />
    </Box>
  );
}
