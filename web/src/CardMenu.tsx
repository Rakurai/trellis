import { IconButton, ListItemText, Menu, MenuItem, SvgIcon } from "@mui/material";
import { useState } from "react";
import { BranchDialog } from "./BranchDialog";
import { type BranchKind, useBranching } from "./branching";
import { MAIN, useBranches } from "./queries";

/**
 * What can be done from a commit card, opened from its header row. On the newest card of a branch that is not Main and
 * integrates nothing, Explore stays on that branch and only fills its composer; elsewhere it makes a branch.
 */
export function CardMenu({ commit, title, branch, newest }: { commit: string; title: string; branch: string; newest: boolean }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const [dialog, setDialog] = useState<BranchKind | null>(null);
  const branching = useBranching();
  const integrating = useBranches().data?.branches.some((view) => view.name === branch && view.integrates !== null) ?? false;
  const here = newest && branch !== MAIN && !integrating;
  const choose = (kind: BranchKind) => {
    setAnchor(null);
    if (kind === "explore" && here) branching.fillComposer(branch, commit);
    else setDialog(kind);
  };
  return (
    <>
      <IconButton size="small" aria-label={`Actions for ${title}`} aria-haspopup="menu" onClick={(event) => setAnchor(event.currentTarget)} sx={{ color: "text.secondary", alignSelf: "center" }}>
        <SvgIcon fontSize="small">
          <path d="M6 10c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2zm12 0c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2zm-6 0c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2z" />
        </SvgIcon>
      </IconButton>
      <Menu anchorEl={anchor} open={anchor !== null} onClose={() => setAnchor(null)}>
        <MenuItem onClick={() => choose("branch")}><ListItemText>Branch from here</ListItemText></MenuItem>
        <MenuItem onClick={() => choose("explore")}><ListItemText>Explore from here</ListItemText></MenuItem>
        {branch !== MAIN && <MenuItem onClick={() => choose("integrate")}><ListItemText>Integrate into Main</ListItemText></MenuItem>}
      </Menu>
      {dialog && <BranchDialog kind={dialog} sha={commit} parent={branch} onClose={() => setDialog(null)} />}
    </>
  );
}
