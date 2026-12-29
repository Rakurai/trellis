import { Alert, Box, Button, Link, Typography } from "@mui/material";
import { useState } from "react";
import { Link as RouterLink } from "react-router-dom";
import { DiscardAction } from "./DiscardAction";
import { type BranchView, useBranches } from "./queries";
import { quiet, sectionLabel } from "./theme";

const listStyle = { m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: "2px" } as const;

/**
 * The branches as a tree by origin, in the order Optimus lists them: a branch sits under the branch it was made from,
 * or at the top when it has no origin or its origin branch is not listed. The default branch, each branch's current
 * workflow and the one holding the run are marked in words.
 */
export function Branches({ open }: { open: string }) {
  const branches = useBranches();
  if (branches.isError) return <Alert severity="error" sx={{ m: 1 }}>{branches.error.message}</Alert>;
  const activity = branches.data?.activity;
  const listed = branches.data?.branches ?? [];
  const names = new Set(listed.map((branch) => branch.name));
  const childrenOf = (name: string | null) =>
    listed.filter((branch) => (name === null ? !branch.origin || !names.has(branch.origin.branch) || branch.origin.branch === branch.name : branch.origin?.branch === name && branch.name !== name));
  return (
    <Box sx={{ p: "6px 8px", display: "flex", flexDirection: "column", gap: "2px" }}>
      <Typography sx={{ ...sectionLabel, p: "0 10px 6px" }}>Branches</Typography>
      {activity && <Typography sx={quiet}>{`Running ${activity.operation} on ${activity.on} (${activity.branch})`}</Typography>}
      <Box component="ul" aria-label="Branches" sx={listStyle}>
        {childrenOf(null).map((branch) => (
          <Branch key={branch.name} branch={branch} open={open} childrenOf={childrenOf} depth={0} />
        ))}
      </Box>
    </Box>
  );
}

function Branch({ branch, open, childrenOf, depth }: { branch: BranchView; open: string; childrenOf: (name: string) => BranchView[]; depth: number }) {
  const [discarding, setDiscarding] = useState(false);
  const children = depth < 64 ? childrenOf(branch.name) : [];
  const words = [
    branch.origin ? `From ${branch.origin.branch} at ${branch.origin.iteration}` : null,
    branch.current !== null ? `Current workflow: ${branch.current}` : branch.has_initial_artifact ? "Current workflow: starting artifact" : "No workflow yet",
  ];
  return (
    <Box component="li">
      <Box sx={{ borderRadius: "7px", bgcolor: branch.name === open ? "#22262D" : "transparent" }}>
        <Link
          component={RouterLink}
          to={`/branch/${branch.name}`}
          aria-current={branch.name === open ? "page" : undefined}
          underline="none"
          sx={{ p: "7px 10px", display: "flex", alignItems: "center", gap: 1, color: "text.primary", fontSize: 13, fontWeight: 600 }}
        >
          <Box component="span" sx={{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis" }}>{branch.name}</Box>
          {branch.running && (
            <Typography component="span" sx={{ ...quiet, fontSize: 11.5, color: "warning.main", display: "flex", alignItems: "center", gap: "5px" }}>
              <Box component="span" aria-hidden sx={{ width: 7, height: 7, borderRadius: "50%", bgcolor: "warning.main" }} />
              Running
            </Typography>
          )}
        </Link>
        <Box sx={{ px: "10px", pb: "7px", display: "flex", flexDirection: "column" }}>
          {branch.default && <Typography component="span" sx={{ ...quiet, fontSize: 11.5 }}>Default</Typography>}
          {words.map((line) => line && <Typography key={line} component="span" sx={{ ...quiet, fontSize: 11.5 }}>{line}</Typography>)}
          {branch.actions.includes("discard") && (
            <Box sx={{ mt: "4px" }}>
              {discarding ? (
                <DiscardAction subject={{ branch: branch.name }} onClose={() => setDiscarding(false)} />
              ) : (
                <Button size="small" color="inherit" onClick={() => setDiscarding(true)} sx={{ fontSize: 11.5, p: 0, minWidth: 0 }}>Discard branch…</Button>
              )}
            </Box>
          )}
        </Box>
      </Box>
      {children.length > 0 && (
        <Box component="ul" sx={{ ...listStyle, pl: "14px", mt: "2px" }}>
          {children.map((child) => (
            <Branch key={child.name} branch={child} open={open} childrenOf={childrenOf} depth={depth + 1} />
          ))}
        </Box>
      )}
    </Box>
  );
}
