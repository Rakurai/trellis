import { Alert, Box, Button, Link, Typography } from "@mui/material";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link as RouterLink } from "react-router-dom";
import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";
import type { components } from "./api/schema";
import { useMainPresentation } from "./mainPresentation";
import { revisionKey, useRevision } from "./MainRevision";
import { studioKey } from "./studio";
import { RecordedChecks } from "./RecordedChecks";

export type AcceptanceReview = components["schemas"]["AcceptanceReview"];

export const acceptanceKey = ["acceptance"] as const;

/** The studio's acceptance review of one result; it re-reads when the attempt changes state. */
function useAcceptanceReview(attemptId: string, state: string) {
  const api = useApi();
  return useQuery({
    queryKey: [...acceptanceKey, attemptId, state],
    retry: false,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/project/attempts/{attempt_id}/acceptance", {
        params: { path: { attempt_id: attemptId } },
      });
      if (error || !data) throw new Error(failureMessage(error, "The acceptance review did not load."));
      return data;
    },
  });
}

/**
 * Where Main stands with this result once Main holds a revision, for a composition that presents Main: the result Main came from says
 * so and links the revision, any other result is a retained one and links both the revision and the result it came from.
 */
function MainStanding({ attemptId, revision }: { attemptId: string; revision: number }) {
  const source = useRevision(String(revision)).data?.source;
  const revisionLink = (
    <Link component={RouterLink} to={`/main/revisions/${revision}`} sx={{ fontSize: 13 }}>
      {`Main revision ${revision}`}
    </Link>
  );
  if (source && source.attempt_id !== attemptId)
    return (
      <Box sx={{ mt: 1 }}>
        <Typography sx={{ fontSize: 13 }}>This result is retained with the project.</Typography>
        <Typography sx={{ fontSize: 13 }}>
          {revisionLink} came from{" "}
          <Link component={RouterLink} to={source.link} sx={{ fontSize: 13 }}>
            another result
          </Link>
          .
        </Typography>
      </Box>
    );
  return (
    <Typography sx={{ fontSize: 13, mt: 1 }}>
      {source ? "Accepted as " : "Main holds "}
      {revisionLink}
    </Typography>
  );
}

/** What accepting this result as Main would publish, the studio's refusals, and the action when it is offered. */
export function AcceptanceRegion({ attemptId, state }: { attemptId: string; state: string }) {
  const api = useApi();
  const queries = useQueryClient();
  const review = useAcceptanceReview(attemptId, state);
  const presented = useMainPresentation() !== null;

  const accept = useMutation({
    mutationFn: async (token: string) => {
      const { data, error } = await api.POST("/api/project/attempts/{attempt_id}/acceptance", {
        params: { path: { attempt_id: attemptId } },
        body: { review_token: token },
      });
      if (error || !data) throw new Error(failureMessage(error, "The result was not accepted."));
      return data;
    },
    onSuccess: () => {
      void queries.invalidateQueries({ queryKey: studioKey });
      void queries.invalidateQueries({ queryKey: acceptanceKey });
      void queries.invalidateQueries({ queryKey: revisionKey });
    },
    onError: () => void queries.invalidateQueries({ queryKey: acceptanceKey }),
  });

  const data = review.data;
  const evidence = data?.evidence ?? null;
  const refusals = data?.offer.kind === "refused" ? data.offer.refusals : [];
  // Once Main holds a revision a presented Main says where this result stands instead of refusing it.
  const held = presented ? (refusals.find((each) => each.kind === "main_has_revision")?.revision ?? (accept.isSuccess ? accept.data.number : null)) : null;
  const listed = held === null ? refusals : refusals.filter((each) => each.kind !== "main_has_revision");

  return (
    <Box component="section" aria-label="Acceptance" sx={{ mt: 3 }}>
      <Typography component="h2" sx={{ fontSize: 14, fontWeight: 600 }}>
        Acceptance
      </Typography>
      {review.isError && (
        <Typography sx={{ fontSize: 13, color: "error.main" }}>{review.error.message}</Typography>
      )}
      {evidence && (
        <>
          {evidence.workflow && (
            <Box component="section" aria-label="Workflow" sx={{ mt: 1 }}>
              <Typography component="h3" sx={{ fontSize: 13, fontWeight: 600 }}>
                Workflow
              </Typography>
              <Box component="ul" sx={{ m: 0, pl: 2 }}>
                {evidence.workflow.nodes.map((node) => (
                  <Typography component="li" key={node.id} sx={{ fontSize: 13 }}>
                    {node.type}
                  </Typography>
                ))}
              </Box>
            </Box>
          )}
          <Typography sx={{ fontSize: 13, mt: 1 }}>Evaluation version {evidence.evaluation_version}</Typography>
          <RecordedChecks checks={evidence.checks} />
          {evidence.warnings.length > 0 && (
            <Alert severity="warning" role="region" aria-label="Warnings" sx={{ mt: 1 }}>
              <Typography component="h3" sx={{ fontSize: 13, fontWeight: 600 }}>
                Warnings
              </Typography>
              <Box component="ul" sx={{ m: 0, pl: 2 }}>
                {evidence.warnings.map((warning) => (
                  <Typography component="li" key={`${warning.kind}/${warning.check}/${warning.slot_id}`} sx={{ fontSize: 13 }}>
                    {warning.message}
                  </Typography>
                ))}
              </Box>
              <Typography sx={{ fontSize: 13, mt: 0.5 }}>
                These are the engine's own findings. Accepting the result is your decision.
              </Typography>
            </Alert>
          )}
        </>
      )}
      {data?.offer.kind === "refused" && listed.length > 0 && (
        <Box component="ul" sx={{ m: 0, mt: 1, pl: 2 }}>
          {listed.map((refusal) => (
            <Typography component="li" key={`${refusal.kind}/${refusal.message}`} sx={{ fontSize: 13 }}>
              {refusal.message}
            </Typography>
          ))}
        </Box>
      )}
      {accept.isError && (
        <Alert severity="error" sx={{ mt: 1 }}>
          {accept.error.message}
        </Alert>
      )}
      {held !== null ? (
        <MainStanding attemptId={attemptId} revision={held} />
      ) : accept.isSuccess ? (
        <Link component={RouterLink} to={`/main/revisions/${accept.data.number}`} sx={{ fontSize: 13, display: "block", mt: 1 }}>
          Main revision {accept.data.number}
        </Link>
      ) : (
        data?.offer.kind === "acceptable" &&
        evidence && (
          <Button
            variant="contained"
            size="small"
            sx={{ mt: 1 }}
            disabled={accept.isPending}
            onClick={() => accept.mutate(evidence.review_token)}
          >
            Accept baseline as Main
          </Button>
        )
      )}
    </Box>
  );
}
