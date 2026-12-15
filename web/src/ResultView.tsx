import { Alert, Box, CircularProgress, Link, Typography } from "@mui/material";
import { Link as RouterLink, useParams } from "react-router-dom";
import { type AttemptView, useAttempt } from "./attempts";

/** The retained result of one attempt, reopened from its stable /results/:attemptId address. */
export function ResultView() {
  const { attemptId = null } = useParams();
  const attempt = useAttempt(attemptId);

  return (
    <Box component="main" sx={{ minHeight: "100vh", bgcolor: "#101114", p: 3 }}>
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

function Attempt({ attempt }: { attempt: AttemptView }) {
  const { result, progress } = attempt;
  return (
    <Box component="section" aria-label="Result" sx={{ mt: 2 }}>
      <Typography component="h1" sx={{ fontSize: 16, fontWeight: 600, mb: 1 }}>
        Result
      </Typography>
      {attempt.state === "running" && <Typography sx={{ fontSize: 13 }}>Running</Typography>}
      {progress && (
        <Typography sx={{ fontSize: 13 }}>
          {progress.completed} of {progress.total} outputs
        </Typography>
      )}
      {result && (
        <>
          <Typography sx={{ fontSize: 13, mb: 2 }}>Evaluation version {result.evaluation_version}</Typography>
          <Box sx={{ display: "flex", flexWrap: "wrap", gap: 2 }}>
            {result.slots.map((slot) => (
              <Box component="figure" key={slot.slot_id} sx={{ m: 0, width: 280 }}>
                <Box
                  component="img"
                  src={slot.image.url}
                  alt={`Output ${slot.index}`}
                  sx={{ width: "100%", borderRadius: "8px", display: "block" }}
                />
                <Box component="figcaption" sx={{ mt: 1 }}>
                  <Box component="ul" sx={{ m: 0, p: 0, listStyle: "none" }}>
                    {Object.entries(slot.scores).map(([axis, value]) => (
                      <Typography component="li" key={axis} sx={{ fontSize: 13 }}>
                        {axis}: {value}
                      </Typography>
                    ))}
                  </Box>
                </Box>
              </Box>
            ))}
          </Box>
        </>
      )}
    </Box>
  );
}
