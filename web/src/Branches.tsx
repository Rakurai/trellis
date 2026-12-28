import { Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, Link, Typography } from "@mui/material";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link as RouterLink } from "react-router-dom";
import { useApi } from "./api/ApiContext";
import { branchesKey, branchLabel, ensureOk, useBranches } from "./queries";
import { quiet, sectionLabel } from "./theme";

/** Main first, then the other branches as the studio lists them. Integration branches and the one holding the run are marked in words. */
export function Branches({ open }: { open: string }) {
  const branches = useBranches();
  const [deleting, setDeleting] = useState<string | null>(null);
  if (branches.isError) return <Alert severity="error" sx={{ m: 1 }}>{branches.error.message}</Alert>;
  const listed = branches.data?.branches ?? [];
  const ordered = [...listed.filter((branch) => branch.default), ...listed.filter((branch) => !branch.default)];
  return (
    <Box sx={{ p: "6px 8px", display: "flex", flexDirection: "column", gap: "2px" }}>
      <Typography sx={{ ...sectionLabel, p: "0 10px 6px" }}>Branches</Typography>
      <Box component="ul" aria-label="Branches" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: "2px" }}>
        {ordered.map((branch) => (
          <Box component="li" key={branch.name} sx={{ display: "flex", alignItems: "center", borderRadius: "7px", bgcolor: branch.name === open ? "#22262D" : "transparent" }}>
            <Link
              component={RouterLink}
              to={`/branch/${branch.name}`}
              aria-current={branch.name === open ? "page" : undefined}
              underline="none"
              sx={{ flex: 1, minWidth: 0, p: "7px 10px", display: "flex", alignItems: "center", gap: 1, color: "text.primary", fontSize: 13, fontWeight: 600 }}
            >
              <Box component="span" sx={{ flex: 1, minWidth: 0, display: "flex", flexDirection: "column" }}>
                <Box component="span" sx={{ overflow: "hidden", textOverflow: "ellipsis" }}>{branchLabel(branch.name)}</Box>
                {branch.integrates && <Typography component="span" sx={{ ...quiet, fontSize: 11.5 }}>Integration</Typography>}
              </Box>
              {branch.running && (
                <Typography component="span" sx={{ ...quiet, fontSize: 11.5, color: "warning.main", display: "flex", alignItems: "center", gap: "5px" }}>
                  <Box component="span" aria-hidden sx={{ width: 7, height: 7, borderRadius: "50%", bgcolor: "warning.main" }} />
                  Running
                </Typography>
              )}
            </Link>
            {!branch.default && !branch.running && (
              <IconButton size="small" aria-label={`Delete branch ${branch.name}`} onClick={() => setDeleting(branch.name)} sx={{ color: "text.secondary", mr: 0.5 }}>
                ×
              </IconButton>
            )}
          </Box>
        ))}
      </Box>
      {deleting && <ConfirmDelete branch={deleting} onClose={() => setDeleting(null)} />}
    </Box>
  );
}

/** The workspace goes to Main by itself when the branch it shows is gone, so a delete only has to refresh the list. */
function ConfirmDelete({ branch, onClose }: { branch: string; onClose: () => void }) {
  const api = useApi();
  const queries = useQueryClient();
  const remove = useMutation({
    mutationFn: async () => ensureOk(await api.DELETE("/api/project/branches/{branch}", { params: { path: { branch } } }), "The studio did not delete the branch."),
    onSuccess: async () => {
      await queries.invalidateQueries({ queryKey: branchesKey });
      onClose();
    },
  });
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="xs">
      <DialogTitle>{`Delete branch ${branch}?`}</DialogTitle>
      <DialogContent sx={{ display: "flex", flexDirection: "column", gap: 2 }}>
        <Typography sx={{ fontSize: 13.5 }}>{`${branch}, its own cards and the messages sent on it are removed. Main is not changed.`}</Typography>
        {remove.isError && <Alert severity="error">{remove.error.message}</Alert>}
      </DialogContent>
      <DialogActions>
        <Button color="inherit" onClick={onClose}>Cancel</Button>
        <Button color="error" variant="contained" disabled={remove.isPending} onClick={() => remove.mutate()}>Delete</Button>
      </DialogActions>
    </Dialog>
  );
}
