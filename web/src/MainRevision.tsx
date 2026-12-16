import { Alert, Box, CircularProgress, Link, Typography } from "@mui/material";
import { useQuery } from "@tanstack/react-query";
import { Link as RouterLink } from "react-router-dom";
import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";
import type { components } from "./api/schema";
import { positionWords, scopeLabel, VERDICT_WORDS } from "./ResultView";

export type RevisionView = components["schemas"]["RevisionView"];

export const revisionKey = ["main-revision"] as const;

/** One Main revision, read from the main branch; a revision that cannot be read fails with the studio's message. */
export function useRevision(number: string | null) {
  const api = useApi();
  return useQuery({
    queryKey: [...revisionKey, number ?? ""],
    enabled: number !== null,
    retry: false,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/project/main/revisions/{number}", {
        params: { path: { number: number ?? "" } },
      });
      if (error || !data) throw new Error(failureMessage(error, "The revision did not load."));
      return data;
    },
  });
}

/** A Main revision, hosted in the workspace region. */
export function RevisionPanel({ revision }: { revision: ReturnType<typeof useRevision> }) {
  return (
    <Box sx={{ p: 3 }}>
      <Link component={RouterLink} to="/integration" sx={{ fontSize: 13 }}>
        Back to Integration
      </Link>
      {revision.isPending && <CircularProgress aria-label="Loading revision" sx={{ display: "block", mt: 3 }} />}
      {revision.isError && (
        <Alert severity="error" sx={{ mt: 2 }}>
          {revision.error.message}
        </Alert>
      )}
      {revision.data && <Revision revision={revision.data} />}
    </Box>
  );
}

function Revision({ revision }: { revision: RevisionView }) {
  const heading = `Main revision ${revision.number}`;
  return (
    <Box component="section" aria-label={heading} sx={{ mt: 2 }}>
      <Typography component="h1" sx={{ fontSize: 16, fontWeight: 600, mb: 1 }}>
        {heading}
      </Typography>
      <Typography sx={{ fontSize: 13 }}>Evaluation version {revision.evaluation_version}</Typography>
      <Typography sx={{ fontSize: 13, mb: 1 }}>{positionWords(revision.source.conversation_position)}</Typography>
      <Link component={RouterLink} to={revision.source.link} sx={{ fontSize: 13 }}>
        Open the source result
      </Link>
      <Box component="section" aria-label="Workflow" sx={{ mt: 2 }}>
        <Typography component="h2" sx={{ fontSize: 14, fontWeight: 600 }}>
          Workflow
        </Typography>
        <Box component="ul" sx={{ m: 0, pl: 2 }}>
          {revision.workflow.nodes.map((node) => (
            <Typography component="li" key={node.id} sx={{ fontSize: 13 }}>
              {node.type}
            </Typography>
          ))}
        </Box>
      </Box>
      <Box component="section" aria-label="Checks" sx={{ mt: 2 }}>
        <Typography component="h2" sx={{ fontSize: 14, fontWeight: 600 }}>
          Checks
        </Typography>
        <Box component="ul" sx={{ m: 0, pl: 2 }}>
          {revision.verdicts.map((check) => (
            <Typography component="li" key={`${check.check_id}/${check.slot_id}`} sx={{ fontSize: 13 }}>
              {check.label}, {check.kind}, {scopeLabel(check.slot_id)}: {VERDICT_WORDS[check.verdict]}
            </Typography>
          ))}
          {revision.missed_optional_targets.map((miss) => (
            <Typography component="li" key={`missed/${miss.check_id}/${miss.slot_id}`} sx={{ fontSize: 13 }}>
              Missed optional target: {miss.label}, {scopeLabel(miss.slot_id)}: {miss.cause === "failed" ? "failed" : "missing evidence"}
            </Typography>
          ))}
        </Box>
      </Box>
      <Box sx={{ display: "flex", flexWrap: "wrap", gap: 2, mt: 2 }}>
        {revision.outputs.map((slot) => (
          <Box component="figure" aria-label={`Output ${slot.index}`} key={slot.slot_id} sx={{ m: 0, width: 280 }}>
            {"image" in slot && slot.image.kind === "available" && (
              <Box component="img" src={slot.image.url} alt={`Output ${slot.index}`} sx={{ width: "100%", borderRadius: "8px", display: "block" }} />
            )}
            {"image" in slot && slot.image.kind === "unavailable" && (
              <Typography sx={{ fontSize: 13, p: 2, border: "1px dashed", borderRadius: "8px" }}>Image unavailable</Typography>
            )}
          </Box>
        ))}
      </Box>
    </Box>
  );
}
