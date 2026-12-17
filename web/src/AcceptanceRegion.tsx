import { Alert, Box, Button, Link, Typography } from "@mui/material";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link as RouterLink } from "react-router-dom";
import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";
import type { components } from "./api/schema";
import { revisionKey } from "./MainRevision";
import { studioKey } from "./studio";
import { VerdictList } from "./VerdictList";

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

/** What accepting this result as Main would publish, the studio's refusals, and the action when it is offered. */
export function AcceptanceRegion({ attemptId, state }: { attemptId: string; state: string }) {
  const api = useApi();
  const queries = useQueryClient();
  const review = useAcceptanceReview(attemptId, state);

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
          <VerdictList verdicts={evidence.verdicts} missed={evidence.missed_optional_targets} />
          {evidence.warnings.length > 0 && (
            <Alert severity="warning" role="region" aria-label="Warnings" sx={{ mt: 1 }}>
              <Typography component="h3" sx={{ fontSize: 13, fontWeight: 600 }}>
                Warnings
              </Typography>
              <Box component="ul" sx={{ m: 0, pl: 2 }}>
                {evidence.warnings.map((warning) => (
                  <Typography component="li" key={`${warning.kind}/${warning.check_id}/${warning.slot_id}`} sx={{ fontSize: 13 }}>
                    {warning.message}
                  </Typography>
                ))}
              </Box>
              <Typography sx={{ fontSize: 13, mt: 0.5 }}>
                Nothing is rescored or changed. Accepting the result is your decision.
              </Typography>
            </Alert>
          )}
        </>
      )}
      {data?.offer.kind === "refused" && (
        <Box component="ul" sx={{ m: 0, mt: 1, pl: 2 }}>
          {data.offer.refusals.map((refusal) => (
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
      {accept.isSuccess ? (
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
