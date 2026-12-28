import { Alert, Box, Button, Typography } from "@mui/material";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import type { components } from "./api/schema";
import { useApi } from "./api/ApiContext";
import { failureKind, failureMessage } from "./api/failureMessage";
import { useBranching } from "./branching";
import { FailureBlock } from "./FailureBlock";
import { branchesKey, type BranchList, type Integrates, short } from "./queries";
import { quiet } from "./theme";

type ApproveFailure = components["schemas"]["ErrorBody"];

/**
 * The top of the centre column on an integration branch: which card it brings into Main, and Approve once the studio
 * offers it. When Main has moved the studio's message comes with Start again.
 */
export function IntegrationBar({ branch, source, approvable, approveFailure }: { branch: string; source: Integrates; approvable: boolean; approveFailure: ApproveFailure | null }) {
  const api = useApi();
  const queries = useQueryClient();
  const navigate = useNavigate();
  const branching = useBranching();
  const approve = useMutation({
    mutationFn: async () => {
      const result = await api.POST("/api/project/branches/{branch}/approve", { params: { path: { branch } } });
      return result.error === undefined ? null : { kind: failureKind(result.error), message: failureMessage(result.error, "The studio did not approve the branch.") };
    },
    onSuccess: async (refusal) => {
      if (refusal) return;
      await Promise.all([queries.invalidateQueries({ queryKey: branchesKey }), queries.invalidateQueries({ queryKey: ["cards"] })]);
      const listed = queries.getQueryData<BranchList>(branchesKey);
      navigate(listed ? `/branch/${listed.default_branch}` : "/");
    },
  });
  const again = useMutation({ mutationFn: () => branching.integrate(branch, source.sha, true), onSuccess: approve.reset });
  const refusal = approve.data;
  const failure = again.error ?? approve.error;

  return (
    <Box sx={{ flex: "none", px: 3, py: 1.5, display: "flex", flexDirection: "column", gap: 1, borderBottom: "1px solid #23262C", bgcolor: "#1A1D22" }}>
      <Typography sx={{ fontSize: 13.5 }}>
        {`This branch brings card ${short(source.sha)}, “${source.title}”, into Main. It is added to Main only when you approve it.`}
      </Typography>
      {approveFailure && (
        <Alert severity="error">
          <FailureBlock message={approveFailure.message} optimus={approveFailure.optimus} />
        </Alert>
      )}
      {refusal && <Alert severity="warning">{refusal.message}</Alert>}
      {failure && <Alert severity="error">{failure.message}</Alert>}
      <Box sx={{ display: "flex", alignItems: "center", gap: 1.5 }}>
        {approvable && !approveFailure && refusal?.kind !== "target_moved" && (
          <>
            <Button variant="contained" disabled={approve.isPending} onClick={() => approve.mutate()}>Approve</Button>
            <Typography sx={quiet}>Adds this branch's result to Main as one card and removes the branch.</Typography>
          </>
        )}
        {refusal?.kind === "target_moved" && (
          <Button variant="contained" disabled={again.isPending} onClick={() => again.mutate()}>Start again</Button>
        )}
      </Box>
    </Box>
  );
}
