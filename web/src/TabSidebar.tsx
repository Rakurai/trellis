import MoreHorizIcon from "@mui/icons-material/MoreHoriz";
import { Box, Button, Chip, IconButton, ListItemButton, Menu, MenuItem, Dialog, DialogActions, DialogContent, DialogTitle, TextField, Typography } from "@mui/material";
import { useState, type ReactNode } from "react";
import { fileUrl, type Change, type StudioProps, type Tab } from "./studio";
import { quiet, sectionLabel } from "./theme";

/** A short, human line for a change: its summary, the instruction it was commissioned with, or its identity. */
export function changeLabel(change: Change): string {
  const source = change.submission?.source ?? {};
  const text: unknown = change.summary ?? source.instruction ?? change.submission?.kind;
  const line = typeof text === "string" ? (text.split("\n")[0] ?? "") : "";
  return line.trim() === "" ? change.id : line.trim();
}

/** What the change is doing or how it ended, without interpreting its phase. */
export function changeStatus(change: Change): { label: string; color: "success" | "error" | "warning" | "default" } {
  if (change.interrupted) return { label: "interrupted", color: "warning" };
  if (change.outcome === "completed") return { label: "done", color: "success" };
  if (change.outcome === "failed") return { label: "failed", color: "error" };
  if (change.outcome === "stopped") return { label: "stopped", color: "warning" };
  return { label: "open", color: "default" };
}

/** The same basis is shown for the composer and the draft action, including failed roots. */
export function draftBasis(tab: Tab, tip?: Change) {
  if (tab.draft) return tab.draft.parent;
  return tip?.outcome === "failed" || tip?.outcome === "stopped" || tip?.interrupted ? tip.parent : tab.tip;
}

function Section({ title, count, children }: { title: string; count?: number; children: ReactNode }) {
  return (
    <Box component="section" aria-label={title} sx={{ display: "flex", flexDirection: "column", gap: "4px", py: 1 }}>
      <Typography sx={{ ...sectionLabel, px: "14px", py: "4px" }}>{count === undefined ? title : `${title} · ${count}`}</Typography>
      {children}
    </Box>
  );
}

/** The left column: one entry per branch. Selecting, renaming, archiving and restoring all go through the guarded act. */
export function TabSidebar({ state, act, busy, tab }: StudioProps & { tab: Tab | null }) {
  const [renaming, setRenaming] = useState<Tab | null>(null);
  const [title, setTitle] = useState("");
  const [showArchived, setShowArchived] = useState(false);
  const [menu, setMenu] = useState<{ anchor: HTMLElement; tab: Tab } | null>(null);
  const byId = new Map(state.changes.map((change) => [change.id, change]));
  const archived = state.archived ?? [];
  const name = (listed: Tab) => listed.title || "Untitled branch";

  const rename = async () => {
    if (renaming && title.trim() !== "") await act("rename", { tab: renaming.id, title: title.trim() });
    setRenaming(null);
  };

  return (
    <Box sx={{ flex: 1, minHeight: 0, overflow: "auto", display: "flex", flexDirection: "column" }}>
      <Section title="Branches" count={state.tabs.length}>
        {state.tabs.map((listed) => {
          const active = listed.id === tab?.id;
          const basis = listed.basis ? byId.get(listed.basis) : undefined;
          const tip = listed.tip ? byId.get(listed.tip) : undefined;
          const image = tip?.runs.flatMap(run => run.outputs ?? []).find(output => output.media_type?.startsWith("image/"));
          const running = listed.entries?.some(entry => "search" in entry &&
            state.optimus?.activity?.some(item => item.id === entry.search));
          const working = listed.pending || running || (tip && !tip.outcome && !tip.interrupted) || tip?.runs.some(run => !run.outcome && !run.interrupted);
          return (
            <Box key={listed.id} sx={{ mx: 1, position: "relative" }}>
              <ListItemButton selected={active} aria-current={active ? "true" : undefined}
                onClick={() => void act("select", { tab: listed.id })}
                sx={{ borderRadius: 1, py: "6px", pl: 1, pr: 5, gap: 1,
                  "&:focus-visible":{outline:"2px solid",outlineColor:"primary.main"} }}>
                {image && <Box component="img" alt="" src={fileUrl(image.path)} sx={{ width: 36, height: 28, objectFit: "cover", borderRadius: 0.5, flexShrink: 0 }} />}
                <Box sx={{minWidth:0}}>
                  <Typography variant="subtitle2" noWrap title={name(listed)} color={active ? "primary" : "text.primary"}>{name(listed)}</Typography>
                  {tip && changeLabel(tip)!==name(listed) && <Typography noWrap sx={quiet}>{changeLabel(tip)}</Typography>}
                  {listed.basis && <Typography noWrap sx={quiet}>{`based on ${basis ? changeLabel(basis) : listed.basis}`}</Typography>}
                  <Box sx={{ display:"flex",gap:0.5,flexWrap:"wrap" }}>
                    {working && <Chip size="small" label="working" color="warning" variant="outlined" />}
                    {listed.replying && <Chip size="small" label="replying" color="primary" variant="outlined" />}
                    {listed.draft && <Chip size="small" label="draft" variant="outlined" />}
                    {listed.external && <Chip size="small" label="external" variant="outlined" />}
                    {listed.outcome === "failed" && <Chip size="small" label="failed tip" color="error" variant="outlined" />}
                    {tip?.outcome==="completed" && tip.runs[0]?.outcome==="failed" && <Chip size="small" label="render failed" color="error" variant="outlined" />}
                  </Box>
                </Box>
              </ListItemButton>
              <IconButton size="small" aria-label={`Actions for ${name(listed)}`} aria-haspopup="menu"
                onClick={(event) => setMenu({ anchor: event.currentTarget, tab: listed })}
                sx={{ position: "absolute", right: 4, top: "50%", transform: "translateY(-50%)" }}>
                <MoreHorizIcon fontSize="small" />
              </IconButton>
            </Box>
          );
        })}
        <Button size="small" disabled={busy} onClick={() => void act("open", { tip: null })} sx={{ alignSelf: "flex-start", mx: "10px" }}>
          + New empty branch
        </Button>
      </Section>

      {archived.length > 0 && (
        <Section title="Archived" count={archived.length}>
          <Button size="small" color="inherit" aria-expanded={showArchived} onClick={() => setShowArchived(!showArchived)} sx={{ alignSelf: "flex-start", mx: "10px" }}>
            {showArchived ? "Hide archived" : "Show archived"}
          </Button>
          {showArchived &&
            archived.map((listed) => (
              <Box key={listed.id} sx={{ mx: "6px", px: "8px", display: "flex", alignItems: "center", gap: 1 }}>
                <Typography noWrap sx={{ fontSize: 13, flex: 1, minWidth: 0 }}>
                  {name(listed)}
                </Typography>
                <Button size="small" disabled={busy} aria-label={`Restore ${name(listed)}`} onClick={() => void act("restore", { tab: listed.id })}>
                  Restore
                </Button>
              </Box>
            ))}
        </Section>
      )}

      <Menu open={menu !== null} anchorEl={menu?.anchor} onClose={() => setMenu(null)}>
        <MenuItem disabled={busy} aria-label={menu ? `Rename ${name(menu.tab)}` : undefined}
          onClick={() => { if (menu) { setTitle(menu.tab.title); setRenaming(menu.tab); } setMenu(null); }}>
          Rename
        </MenuItem>
        <MenuItem disabled={busy} aria-label={menu ? `Archive ${name(menu.tab)}` : undefined}
          onClick={() => { if (menu) void act("archive", { tab: menu.tab.id }); setMenu(null); }}>
          Archive
        </MenuItem>
      </Menu>

      <Dialog open={renaming !== null} onClose={() => setRenaming(null)} fullWidth maxWidth="xs">
        <DialogTitle>Rename branch</DialogTitle>
        <DialogContent sx={{ pt: "8px !important" }}>
          <TextField autoFocus fullWidth label="Branch name" value={title} onChange={(event) => setTitle(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") void rename(); }} />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setRenaming(null)}>Cancel</Button>
          <Button variant="contained" disabled={title.trim() === ""} onClick={() => void rename()}>
            Rename
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
}
