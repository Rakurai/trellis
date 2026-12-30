import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Box, Button, ButtonBase, IconButton, Popper, Typography } from "@mui/material";
import BrokenImageOutlined from "@mui/icons-material/BrokenImageOutlined";
import CheckCircle from "@mui/icons-material/CheckCircle";
import Close from "@mui/icons-material/Close";
import VisibilityOutlined from "@mui/icons-material/VisibilityOutlined";
import { PictureCompare, PictureViewer } from "./PictureViewer";
import { changePictures, workspacePictures, type Picture } from "./pictureData";
import { fileUrl, type StudioState } from "./studio";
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
};

const idle: PictureState = { selected: [], notice: null, toggle: () => {}, remove: () => {}, clear: () => {}, view: () => {}, compare: () => {} };
const Context = createContext<PictureState>(idle);

/** The project's picture selection. Without a provider nothing is selected and every action does nothing. */
export const usePictures = () => useContext(Context);

/** One selection for the open project plus the viewer and compare dialogs. Mount it once per project so a switch clears it. */
export function PictureProvider({ children }: { children?: ReactNode }) {
  const [state, setState] = useState<{ selected: Picture[]; notice: string | null }>({ selected: [], notice: null });
  const [viewing, setViewing] = useState<Viewing | null>(null);
  const [comparing, setComparing] = useState(false);

  const toggle = useCallback((picture: Picture) => setState((s) => toggled(s.selected, picture)), []);
  const remove = useCallback((path: string) => setState((s) => ({ selected: s.selected.filter((p) => p.path !== path), notice: null })), []);
  const clear = useCallback(() => setState({ selected: [], notice: null }), []);
  const view = useCallback((picture: Picture, gallery: Picture[]) => {
    const found = gallery.findIndex((p) => p.path === picture.path);
    setViewing(found < 0 ? { gallery: [picture], index: 0 } : { gallery, index: found });
  }, []);
  const compare = useCallback(() => setComparing(true), []);
  const value = useMemo(() => ({ ...state, toggle, remove, clear, view, compare }), [state, toggle, remove, clear, view, compare]);

  return (
    <Context.Provider value={value}>
      {children}
      {viewing && <PictureViewer gallery={viewing.gallery} index={viewing.index} onIndex={(index) => setViewing({ ...viewing, index })} onClose={() => setViewing(null)} />}
      {comparing && state.selected.length > 1 && <PictureCompare pictures={state.selected} onClose={() => setComparing(false)} />}
    </Context.Provider>
  );
}

const saveOriginals = (pictures: Picture[]) => {
  for (const p of pictures) {
    const link = document.createElement("a");
    link.href = fileUrl(p.path);
    link.download = baseName(p.path);
    link.click();
  }
};

function Thumb({ picture, height, missing, onMissing }: { picture: Picture; height: number; missing: boolean; onMissing: () => void }) {
  if (missing) {
    return (
      <Box title={picture.path} sx={{ height, minWidth: height, px: 0.5, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", color: "text.secondary", bgcolor: "background.default" }}>
        <BrokenImageOutlined fontSize={height < 80 ? "small" : "medium"} />
        <Typography variant="caption">Missing</Typography>
      </Box>
    );
  }
  return <Box component="img" src={fileUrl(picture.path)} alt="" loading="lazy" onError={onMissing} sx={{ display:"block", height, width:"100%", objectFit:"contain", bgcolor:"background.default" }} />;
}

/**
 * A proportional thumbnail with its controls. Click or Enter toggles selection, View opens the gallery,
 * a delayed hover (or the P key) shows a larger preview that Escape dismisses. Nothing here changes the workflow.
 */
export function PictureTile({ picture, gallery, compact = false }: { picture: Picture; gallery: Picture[]; compact?: boolean }) {
  const { selected, toggle, view } = usePictures();
  const order = selected.findIndex((p) => p.path === picture.path);
  const on = order >= 0;
  const [missingPath, setMissingPath] = useState<string | null>(null);
  const missing = missingPath === picture.path;
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const height = compact ? 58 : 108;
  const identity = [picture.label,...provenance(picture).filter(part=>!part.startsWith("seed "))].join(" · ");
  const label = picture.reference ? "Reference" : picture.sample ? "R"+picture.runNumber+" S"+picture.sample : picture.label;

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
    <Box sx={{ display: "inline-flex", flexDirection: "column", width: compact ? 104 : 150, minWidth: 96, maxWidth: "100%", border: 2, borderColor: on ? "primary.main" : "divider", borderRadius: 1, overflow: "hidden", bgcolor: "background.paper" }}>
      <ButtonBase aria-label={`Select ${identity}`} aria-pressed={on} aria-keyshortcuts="P" aria-describedby={anchor ? "picture-preview" : undefined}
        onClick={() => toggle(picture)} onKeyDown={onKeyDown}
        onMouseEnter={(e) => hover(e.currentTarget)} onMouseLeave={stop} onBlur={stop}
        sx={{ position: "relative", display: "block", width: "100%", "&:focus-visible": { outline: 2, outlineStyle: "solid", outlineColor: "primary.main", outlineOffset: -2 } }}>
        <Thumb picture={picture} height={height} missing={missing} onMissing={() => setMissingPath(picture.path)} />
        {on && (
          <Box sx={{ position: "absolute", top: 4, left: 4, display: "flex", alignItems: "center", gap: 0.25, px: 0.5, borderRadius: 1, bgcolor: "primary.main", color: "primary.contrastText", typography: "caption", fontWeight: 700 }}>
            <CheckCircle sx={{ fontSize: 14 }} />{order + 1}
          </Box>
        )}
      </ButtonBase>
      <Box sx={{ display: "flex", alignItems: "center", gap: 0.5, pl: 0.75, height: 28 }}>
        <Typography noWrap sx={{ ...quiet, flex: 1, minWidth: 0 }} title={picture.path}>{label}</Typography>
        <IconButton size="small" aria-label={`View ${identity}`} onClick={() => view(picture, gallery)}><VisibilityOutlined fontSize="small" /></IconButton>
      </Box>
      <Popper open={anchor !== null} anchorEl={anchor?.parentElement} placement="top" modifiers={[{name:"offset",options:{offset:[0,6]}},{name:"flip",options:{fallbackPlacements:["left","right","bottom"]}},{name:"preventOverflow",options:{padding:6}}]} id="picture-preview" role="tooltip" sx={{ zIndex: "tooltip", pointerEvents: "none" }}>
        <Box sx={{ p: 0.5, bgcolor: "background.paper", border: 1, borderColor: "divider", borderRadius: 1, boxShadow: 6, maxWidth:"min(360px,90vw)" }}>
          <img src={fileUrl(picture.path)} alt={`Preview of ${picture.label}`} style={{ display: "block", maxWidth: "100%", maxHeight:"min(32vh,300px)" }} />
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
  return (
    <Box component="li" sx={{ display: "flex", alignItems: "center", flexShrink: 0, listStyle: "none", border: 1, borderColor: "divider", borderRadius: 1, overflow: "hidden" }}>
      <Box sx={{ position:"relative", width:76 }}>
        <Thumb picture={picture} height={60} missing={missingPath === picture.path} onMissing={() => setMissingPath(picture.path)} />
        <Box sx={{ position: "absolute", top: 2, left: 2, px: 0.5, borderRadius: 1, bgcolor: "primary.main", color: "primary.contrastText", typography: "caption", fontWeight: 700 }} aria-label={`Selection ${order}`}>{order}</Box>
      </Box>
      <Box sx={{display:{xs:"none",lg:"block"},width:92,px:0.5}} title={picture.path}>
        <Typography variant="caption" noWrap component="div">{picture.label}</Typography>
        <Typography noWrap sx={quiet}>{picture.sample ? "Run " + picture.runNumber + " · S" + picture.sample : picture.workspace || "Reference"}</Typography>
      </Box>
      <Box sx={{ display: "flex", flexDirection: "column" }}>
        <IconButton size="small" aria-label={`View selected ${identity}`} onClick={open}><VisibilityOutlined fontSize="small" /></IconButton>
        <IconButton size="small" aria-label={`Remove ${identity} from selection`} onClick={() => remove(picture.path)}><Close fontSize="small" /></IconButton>
      </Box>
    </Box>
  );
}

/** The project's selection in selection order. Absent while nothing is selected. */
export function PictureDrawer({state}: {state?: StudioState}) {
  const { selected, notice, clear, compare } = usePictures();
  if (selected.length === 0) return null;
  return (
    <Box component="section" aria-label="Selected pictures" sx={{ display: "flex", alignItems: "center", gap: 1, minHeight: 72, px: 1, py: "6px", flexDirection: { xs: "column", sm:"row" }, borderTop: 1, borderColor: "divider", bgcolor: "background.paper" }}>
      <Box component="ol" sx={{ display: "flex", gap: 1, m: 0, p: 0, width:"100%", flex:{xs:"none", sm:1}, minWidth: 0, overflowX: "auto" }}>
        {selected.map((p, i) => <DrawerItem key={p.path} picture={p} order={i + 1} state={state} />)}
      </Box>
      <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap", justifyContent: "flex-end" }}>
        <Typography sx={quiet}>{selected.length} of {SELECTION_LIMIT} selected</Typography>
        {notice && <Typography role="status" sx={{ typography: "caption", color: "warning.main" }}>{notice}</Typography>}
        <Button variant="contained" disabled={selected.length < 2} onClick={compare}>Compare</Button>
        <Button onClick={() => saveOriginals(selected)}>Save originals</Button>
        <Button onClick={clear}>Clear</Button>
      </Box>
    </Box>
  );
}
