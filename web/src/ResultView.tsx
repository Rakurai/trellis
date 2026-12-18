import { Alert, AlertTitle, Box, Button, CircularProgress, Link, Typography } from "@mui/material";
import type { ReactNode } from "react";
import { Link as RouterLink, useNavigate, useParams } from "react-router-dom";
import { AcceptanceRegion } from "./AcceptanceRegion";
import { type AttemptView, useAttempt } from "./attempts";
import { IterationCard } from "./IterationCard";
import { useIteration } from "./iteration";
import { RecordedAttemptDetails } from "./RecordedAttemptDetails";
import { RecordedChecks } from "./RecordedChecks";
import { useMakeFork } from "./forkQueries";
import { Disclosure } from "./Disclosure";
import { useMainPresentation } from "./mainPresentation";

/** The retained result of one attempt, reopened from its stable /results/:attemptId address, hosted in the workspace region. */
export function ResultView() {
  const { attemptId = null } = useParams();
  const attempt = useAttempt(attemptId);
  const presentation = useMainPresentation();

  return (
    <Box sx={{ p: 3 }}>
      <Link component={RouterLink} to="/integration" sx={{ fontSize: 13 }}>
        {`Back to ${presentation?.name ?? "Integration"}`}
      </Link>
      {presentation?.Results && attemptId !== null && <presentation.Results current={attemptId} />}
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

type ResultView = NonNullable<AttemptView["result"]>;

/** The words that explain a slot that did not simply score; null for a scored slot the engine recorded no failed check for. */
function explainSlot(slot: ResultView["slots"][number]): string | null {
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
      return slot.checks?.some((check) => check.status === "failed") ? "The engine recorded a failed check for this output." : null;
  }
}

/** What a result says about its evidence when the scores are not a measured judgment of the image; none for a measured or unrecorded one. */
const EVIDENCE_STATEMENTS = {
  placeholder: "Placeholder evidence. These scores come from a placeholder scorer, so they are not a judgment of the image.",
  unjudged: "Unjudged evidence. The evaluator kept the images but scored none of them. This is not a failed check.",
  unfamiliar: "Unfamiliar evaluator. Its scores are shown, but their scale is unknown.",
} as const;

/** The statement for evidence that is not a measured judgment, or null; every kind is handled. */
function evidenceStatement(evidence: ResultView["evidence"]): string | null {
  switch (evidence.kind) {
    case "placeholder":
    case "unjudged":
    case "unfamiliar":
      return EVIDENCE_STATEMENTS[evidence.kind];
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

/** The attempt's iteration card when a source supplies it. A source that fails is reported with its reason; with none supplied nothing shows. */
function IterationEvidence({
  iteration,
  presented,
  imageName,
  measure,
}: {
  iteration: ReturnType<typeof useIteration>;
  presented: boolean;
  imageName?: string;
  measure?: ReactNode;
}) {
  if (iteration.isError)
    return (
      <Alert severity="warning" sx={{ mb: 2, maxWidth: 560 }}>
        <AlertTitle>Iteration record unavailable</AlertTitle>
        <Typography sx={{ fontSize: 13 }}>{iteration.error.message}</Typography>
      </Alert>
    );
  return iteration.data ? <IterationCard record={iteration.data} identitiesCollapsed={presented} imageName={imageName} measure={measure} /> : null;
}

function Attempt({ attempt }: { attempt: AttemptView }) {
  const { result } = attempt;
  const statement = result === null ? null : evidenceStatement(result.evidence);
  const presentation = useMainPresentation();
  const presented = presentation !== null;
  const Measure = presentation?.Measure;
  const iteration = useIteration(attempt.attempt_id);
  // On Main the card carries the first retained picture as that output, so its slot shows no second copy; any other result keeps its slot images.
  const cardSlot =
    presented && iteration.data?.execution.status === "succeeded" && iteration.data.output.state === "retained"
      ? result?.slots.find((slot) => "image" in slot && slot.image.kind === "available")
      : undefined;
  const position = <Typography sx={{ fontSize: 13, mb: 1 }}>{positionWords(attempt.conversation_position)}</Typography>;
  const checks =
    result === null ? null : (
      <Box component="section" aria-label="Checks" sx={{ mb: 2 }}>
        <Typography component="h2" sx={{ fontSize: 14, fontWeight: 600 }}>
          Checks
        </Typography>
        {statement !== null && <Typography sx={{ fontSize: 13 }}>{statement}</Typography>}
        <RecordedChecks checks={result.checks ?? {}} />
        <Typography sx={{ fontSize: 13 }}>Evaluation version {result.evaluation_version}</Typography>
      </Box>
    );
  return (
    <Box component="section" aria-label="Result" sx={{ mt: 2 }}>
      <Typography component="h1" sx={{ fontSize: 16, fontWeight: 600, mb: 1 }}>
        Result
      </Typography>
      {!presented && position}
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
      <IterationEvidence iteration={iteration} presented={presented} imageName={cardSlot && `Output ${cardSlot.index}`} measure={Measure && <Measure attemptId={attempt.attempt_id} />} />
      <RecordedAttemptDetails attempt={attempt} />
      {presented && (
        <Disclosure label="Checks and record details">
          {checks}
        </Disclosure>
      )}
      {result && (
        <>
          {!presented && checks}
          {attempt.state === "complete" && result.slots.every((slot) => slot.status === "missing") && (
            <Typography sx={{ fontSize: 13, mb: 2 }}>The run ended without producing any usable output.</Typography>
          )}
          <Box sx={{ display: "flex", flexWrap: "wrap", gap: 2 }}>
            {result.slots.map((slot) => {
              const explanation = explainSlot(slot);
              return (
                <Box component="figure" aria-label={`Output ${slot.index}`} key={slot.slot_id} sx={{ m: 0, width: 280 }}>
                  {"image" in slot && slot.image.kind === "available" && slot !== cardSlot && (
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
                    {"image" in slot && slot.image.kind === "available" && slot.image.download && (
                      <Link
                        href={slot.image.download.url}
                        download={slot.image.download.filename}
                        sx={{ fontSize: 13, display: "inline-block", mt: 0.5 }}
                      >
                        Download Output {slot.index}
                      </Link>
                    )}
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
