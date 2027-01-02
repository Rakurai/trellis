import { MediaPreview } from "./MediaView";
import { useMediaUrls } from "./media";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Box, Button, ButtonBase, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, Popper, Typography } from "@mui/material";
import BrokenImageOutlined from "@mui/icons-material/BrokenImageOutlined";
import CheckCircle from "@mui/icons-material/CheckCircle";
import Close from "@mui/icons-material/Close";
import LockOutlined from "@mui/icons-material/LockOutlined";
import Refresh from "@mui/icons-material/Refresh";
import VisibilityOutlined from "@mui/icons-material/VisibilityOutlined";
import { PictureCompare, PictureViewer } from "./PictureViewer";
import { changePictures, workspacePictures, sourceKey, type Picture } from "./pictureData";
import { fieldsOf, type Act, type StudioState } from "./studio";
import { quiet } from "./theme";
import { PREVIEW_DELAY_MS, SELECTION_LIMIT, baseName, provenance, toggled } from "./viewer";

type Viewing = { gallery: Picture[]; index: number };
type PictureState = {
  /** Selected files in selection order, at most four. */
  selected: Picture[];
  /** Why the last selection was refused, until the selection next changes. */
  notice: string | null;
  toggle: (picture: Picture) => void;
  remove: (path: string) => void;
  clear: () => void;
  /** Open one picture of a gallery in the viewer without selecting it. */
  view: (picture: Picture, gallery: Picture[]) => void;
  compare: () => void;
  /** Whether this picture is a managed sample's output that can be locked from here. */
  lockable: (picture: Picture) => boolean;
  /** Prepare the next draft on the selected branch from this sample. */
  lock: (picture: Picture) => void;
};

/** The service's refusal when the destination draft is modified; the operator may open a new branch instead. */

type Refusal = { picture: Picture; message: string; offerBranch: boolean };
const refusalText = (error: unknown) =>
  fieldsOf(error).map((f) => (f.field === "branch" || f.field === "studio" || f.field === "request" ? f.message : `${f.field} · ${f.message}`)).join("\n");

const idle: PictureState = { selected: [], notice: null, toggle: () => {}, remove: () => {}, clear: () => {}, view: () => {}, compare: () => {}, lockable: () => false, lock: () => {} };
const Context = createContext<PictureState>(idle);

/** The project's picture selection. Without a provider nothing is selected and every action does nothing. */
export const usePictures = () => useContext(Context);

/** One selection for the open project plus the viewer and compare dialogs. Mount it once per project so a switch clears it. */
export function PictureProvider({ children, studio, act, busy = false }: { children?: ReactNode; studio?: StudioState; act?: Act; busy?: boolean }) {
  const [state, setState] = useState<{ selected: Picture[]; notice: string | null }>({ selected: [], notice: null });
  const [viewing, setViewing] = useState<Viewing | null>(null);
  const [comparing, setComparing] = useState(false);
  const [locking, setLocking] = useState(false);
  const [refusal, setRefusal] = useState<Refusal | null>(null);
  const tab = studio ? (studio.tabs.find((t) => t.id === studio.active) ?? studio.tabs[0])?.id : undefined;

  const toggle = useCallback((picture: Picture) => setState((s) => toggled(s.selected, picture)), []);
  const remove = useCallback((path: string) => setState((s) => ({ selected: s.selected.filter((p) => p.path !== path), notice: null })), []);
  const clear = useCallback(() => setState({ selected: [], notice: null }), []);
  const view = useCallback((picture: Picture, gallery: Picture[]) => {
    const found = gallery.findIndex((p) => sourceKey(p) === sourceKey(picture));
    setViewing(found < 0 ? { gallery: [picture], index: 0 } : { gallery, index: found });
  }, []);
  const compare = useCallback(() => setComparing(true), []);
  const lockable = useCallback((p: Picture) => !!(act && tab && p.change && p.sampleId && p.outputId) && !busy && !locking, [act, tab, busy, locking]);
  const lockSample = useCallback(async (picture: Picture, branch: boolean) => {
    if (!act || !tab || !picture.change || !picture.sampleId || !picture.outputId) return;
    setLocking(true);
    try {
      await act("lock_sample", { tab, change: picture.change, sample: picture.sampleId, output: picture.outputId, branch });
      setRefusal(null);
    } catch (error) {
      const offerBranch = !branch && fieldsOf(error).some((f) => f.field === "branch");
      setRefusal({ picture, message: refusalText(error), offerBranch });
    } finally {
      setLocking(false);
    }
  }, [act, tab]);
  const lock = useCallback((picture: Picture) => void lockSample(picture, false), [lockSample]);
  const value = useMemo(() => ({ ...state, toggle, remove, clear, view, compare, lockable, lock }), [state, toggle, remove, clear, view, compare, lockable, lock]);

  return (
    <Context.Provider value={value}>
      {children}
      {viewing && <PictureViewer gallery={viewing.gallery} index={viewing.index} onIndex={(index) => setViewing({ ...viewing, index })} onClose={() => setViewing(null)} />}
      {comparing && state.selected.length > 1 && <PictureCompare pictures={state.selected} onClose={() => setComparing(false)} />}
      {refusal && (
        <Dialog open onClose={() => setRefusal(null)} aria-labelledby="lock-refused-title">
          <DialogTitle id="lock-refused-title">Lock sample settings</DialogTitle>
          <DialogContent>
            <Typography role="alert" sx={{ whiteSpace: "pre-line" }}>{refusal.message}</Typography>
            {refusal.offerBranch && <Typography sx={quiet}>Open the locked settings on a new branch to keep the existing draft.</Typography>}
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setRefusal(null)}>{refusal.offerBranch ? "Cancel" : "Close"}</Button>
            {refusal.offerBranch && <Button variant="contained" disabled={locking || busy} onClick={() => void lockSample(refusal.picture, true)}>Open on new branch</Button>}
          </DialogActions>
        </Dialog>
      )}
    </Context.Provider>
  );
}

const saveOriginals = (pictures: Picture[], fileUrl: (path: string) => string) => {
  for (const p of pictures) {
    const link = document.createElement("a");
    link.href = fileUrl(p.path);
    link.download = baseName(p.path);
    link.click();
  }
};

function Thumb({ picture, height, missing, onMissing }: { picture: Picture; height: number|string; missing: boolean; onMissing: () => void }) {
  if (missing) {
    return (
      <Box title={picture.path} sx={{ height, minWidth: height, px: 0.5, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", color: "text.secondary", bgcolor: "background.default" }}>
        <BrokenImageOutlined fontSize={typeof height==="number" && height < 80 ? "small" : "medium"} />
        {(typeof height==="string" || height >= 48) && <Typography variant="caption">Missing</Typography>}
      </Box>
    );
  }
  return <MediaPreview path={picture.path} mediaType={picture.media_type} label="" onMissing={onMissing} style={{ display:"block", height, width:"100%", objectFit:"contain" }} />;
}

/**
 * A proportional thumbnail with its controls. Click or Enter toggles selection, View opens the gallery,
 * a delayed hover (or the P key) shows a larger preview that Escape dismisses. Nothing here changes the workflow.
 */
export function PictureTile({ picture, gallery, compact = false }: { picture: Picture; gallery: Picture[]; compact?: boolean }) {
  const { selected, toggle, view, lockable, lock } = usePictures();
  const order = selected.findIndex((p) => sourceKey(p) === sourceKey(picture));
  const on = order >= 0;
  const [missingPath, setMissingPath] = useState<string | null>(null);
  const [tries, setTries] = useState(0);
  const select = useRef<HTMLButtonElement>(null);
  const missing = missingPath === picture.path;
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const height = compact ? 36 : "clamp(96px, 15vh, 180px)";
  /** Reload this thumbnail only. Selection is untouched and focus moves to the tile because the Retry button leaves. */
  const retry = () => { setMissingPath(null); setTries((n) => n + 1); select.current?.focus(); };
  const identity = [picture.label,...provenance(picture).filter(part=>!part.startsWith("seed "))].join(" · ");
  const stop = () => { window.clearTimeout(timer.current); setAnchor(null); };
  useEffect(() => () => window.clearTimeout(timer.current), []);
  useEffect(() => {
    if (!anchor) return;
    const onKey = (e: globalThis.KeyboardEvent) => { if (e.key === "Escape") setAnchor(null); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [anchor]);

  const hover = (el: HTMLElement) => {
    window.clearTimeout(timer.current);
    if (!missing) timer.current = window.setTimeout(() => setAnchor(el), PREVIEW_DELAY_MS);
  };
  const onKeyDown = (e: KeyboardEvent<HTMLElement>) => {
    if ((e.key === "p" || e.key === "P") && !missing) setAnchor(anchor ? null : e.currentTarget);
  };

  return (
    <Box onFocus={(e) => e.currentTarget.scrollIntoView?.({ block: "nearest", inline: "nearest" })} sx={{
      position: "relative", width: compact ? 80 : "clamp(140px, 19vh, 225px)", maxWidth: "100%",
      borderRadius: 1, overflow: "hidden", outline: on ? "2px solid" : undefined,
      outlineColor: "primary.main", outlineOffset: -2,
      "& .picture-actions": { opacity: 0, pointerEvents: "none" },
      "&:hover .picture-actions, &:focus-within .picture-actions": { opacity: 1, pointerEvents: "auto" },
      "@media (hover: none)": { "& .picture-actions": { opacity: 1, pointerEvents: "auto" } },
    }}>
      <ButtonBase ref={select} aria-label={`Select ${identity}`} aria-pressed={on} aria-keyshortcuts="P" aria-describedby={anchor ? "picture-preview" : undefined}
        onClick={() => toggle(picture)} onKeyDown={onKeyDown}
        onFocus={e=>{if(e.currentTarget.matches(":focus-visible")) hover(e.currentTarget)}} onMouseEnter={(e) => hover(e.currentTarget)} onMouseLeave={stop} onBlur={stop}
        sx={{ position: "relative", display: "block", width: "100%", "&:focus-visible": { outline: "3px dashed", outlineColor: "common.white", outlineOffset: -5, boxShadow: "inset 0 0 0 5px rgba(0,0,0,.6)" } }}>
        <Thumb key={tries} picture={picture} height={height} missing={missing} onMissing={() => setMissingPath(picture.path)} />
        {on && (
          <Box sx={{ position: "absolute", top: 4, left: 4, display: "flex", alignItems: "center", gap: 0.25, px: 0.5, borderRadius: 1, bgcolor: "primary.main", color: "primary.contrastText", typography: "caption", fontWeight: 700 }}>
            <CheckCircle sx={{ fontSize: 14 }} />{order + 1}
          </Box>
        )}
      </ButtonBase>
      {picture.kind === "reference" && !on && <Typography variant="caption" sx={{ position: "absolute", top: 0, left: 0, px: 0.5, bgcolor: "background.paper", pointerEvents: "none" }}>Reference</Typography>}
      <Box className="picture-actions" sx={{ position: "absolute", bottom: 2, right: 2, display: "flex", borderRadius: 1, bgcolor: "rgba(0,0,0,.7)" }}>
        {missing && <IconButton size="small" sx={{ p: 0.25 }} aria-label={`Retry loading ${identity}`} title="Retry loading" onClick={retry}><Refresh fontSize="small" /></IconButton>}
        {lockable(picture) && <IconButton size="small" sx={{ p: 0.25 }} aria-label={`Lock settings of ${identity}`} title="Lock sample settings" onClick={() => lock(picture)}><LockOutlined fontSize="small" /></IconButton>}
        <IconButton size="small" sx={{ p: 0.25 }} aria-label={`View ${identity}`} title="View" onClick={() => view(picture, gallery)}><VisibilityOutlined fontSize="small" /></IconButton>
      </Box>
      <Popper open={anchor !== null} anchorEl={anchor?.parentElement} placement="top" modifiers={[{name:"offset",options:{offset:[0,6]}},{name:"flip",options:{fallbackPlacements:["left","right","bottom"]}},{name:"preventOverflow",options:{padding:6}}]} id="picture-preview" role="tooltip" sx={{ zIndex: "tooltip", pointerEvents: "none" }}>
        <Box sx={{ p: 0.5, bgcolor: "background.paper", border: 1, borderColor: "divider", borderRadius: 1, boxShadow: 6, maxWidth:"min(360px,90vw)" }}>
          <MediaPreview path={picture.path} mediaType={picture.media_type} label={`Preview of ${picture.label}`} style={{ display: "block", maxWidth: "100%", maxHeight:"min(32vh,300px)" }} />
          <Typography sx={{...quiet,display:"-webkit-box",WebkitLineClamp:3,WebkitBoxOrient:"vertical",overflow:"hidden",overflowWrap:"anywhere"}}>{[picture.label, ...provenance(picture)].join(" · ")}</Typography>
        </Box>
      </Popper>
    </Box>
  );
}

function DrawerItem({ picture, order, state }: { picture: Picture; order: number; state?: StudioState }) {
  const { remove, view } = usePictures();
  const change = state?.changes.find(item => item.id === picture.change);
  const workspace = state?.workspaces.find(item => item.id === picture.workspace);
  const identity=[picture.label,...provenance(picture)].join(" · ");
  const open = () => view(picture, change ? changePictures(change) : workspace ? workspacePictures(workspace) : [picture]);
  const [missingPath, setMissingPath] = useState<string | null>(null);
  const [tries, setTries] = useState(0);
  const viewButton = useRef<HTMLButtonElement>(null);
  const retry = () => { setMissingPath(null); setTries((n) => n + 1); viewButton.current?.focus(); };
  return (
    <Box component="li" onFocus={(e) => e.currentTarget.scrollIntoView?.({ block: "nearest", inline: "nearest" })}
      sx={{ display: "flex", alignItems: "center", flexShrink: 0, listStyle: "none", border: 1, borderColor: "divider", borderRadius: 1, overflow: "hidden" }}>
      <Box sx={{ position:"relative", width:76 }}>
        <Thumb key={tries} picture={picture} height={60} missing={missingPath === picture.path} onMissing={() => setMissingPath(picture.path)} />
        <Box sx={{ position: "absolute", top: 2, left: 2, px: 0.5, borderRadius: 1, bgcolor: "primary.main", color: "primary.contrastText", typography: "caption", fontWeight: 700 }} aria-label={`Selection ${order}`}>{order}</Box>
      </Box>
      <Box sx={{display:{xs:"none",lg:"block"},width:92,px:0.5}} title={picture.path}>
        <Typography variant="caption" noWrap component="div">{picture.label}</Typography>
        <Typography noWrap sx={quiet}>{picture.kind === "reference" ? "Reference" : change?.summary || picture.workspace || picture.change}</Typography>
      </Box>
      <Box sx={{ display: "flex", flexDirection: "column" }}>
        {missingPath === picture.path && <IconButton size="small" aria-label={`Retry loading ${identity}`} onClick={retry}><Refresh fontSize="small" /></IconButton>}
        <IconButton ref={viewButton} size="small" aria-label={`View selected ${identity}`} title="View" onClick={open}><VisibilityOutlined fontSize="small" /></IconButton>
        <IconButton size="small" aria-label={`Remove ${identity} from selection`} title="Remove from selection" onClick={() => remove(picture.path)}><Close fontSize="small" /></IconButton>
      </Box>
    </Box>
  );
}

/** The project's selection in selection order. Absent while nothing is selected. */
export function PictureDrawer({state}: {state?: StudioState}) {
  const {download: fileUrl} = useMediaUrls();
  const { selected, notice, clear, compare } = usePictures();
  if (selected.length === 0) return null;
  const drafting = !!(state?.tabs.find((t) => t.id === state.active) ?? state?.tabs[0])?.draft;
  return (
    <Box component="section" aria-label="Selected pictures" sx={{ display: "flex", alignItems: "center", gap: 1, minHeight: 72, maxHeight: "40vh", overflowY: "auto", px: 1, py: "6px", flexDirection: { xs: "column", sm:"row" }, borderTop: 1, borderColor: "divider", bgcolor: "background.paper" }}>
      <Box component="ol" sx={{ display: "flex", gap: 1, m: 0, p: 0, width:"100%", flex:{xs:"none", sm:1}, minWidth: 0, overflowX: "auto" }}>
        {selected.map((p, i) => <DrawerItem key={p.path} picture={p} order={i + 1} state={state} />)}
      </Box>
      <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap", justifyContent: "flex-end", minWidth: 0, maxWidth: { sm: "58%", lg: 460 } }}>
        <Typography sx={{ ...quiet, flexShrink: 0, display: { xs: "none", lg: "block" } }}>{selected.length} of {SELECTION_LIMIT} selected</Typography>
        <Typography sx={{ ...quiet, display: { lg: "none" } }}>{selected.length}/{SELECTION_LIMIT}</Typography>
        {notice && <Typography role="status" sx={{ typography: "caption", color: "warning.main" }}>{notice}</Typography>}
        <Button variant={drafting ? "outlined" : "contained"} disabled={selected.length < 2} onClick={compare}>Compare</Button>
        <Button onClick={() => saveOriginals(selected, fileUrl)}>Save originals</Button>
        <Button onClick={clear} aria-describedby="clear-tray-scope">Clear tray</Button>
        <Typography id="clear-tray-scope" sx={{ ...quiet, flexBasis: "100%", textAlign: "right" }}>
          Clears tray links in Chat. Direct attachments, restored messages and workflow inputs stay.
        </Typography>
      </Box>
    </Box>
  );
}
