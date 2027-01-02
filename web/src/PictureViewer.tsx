import { MediaView } from "./MediaView";
import { useMediaUrls } from "./media";
import { useRef, useState, type KeyboardEvent, type Ref } from "react";
import { Box, Button, Dialog, DialogTitle, FormControlLabel, IconButton, Stack, Switch, Typography } from "@mui/material";
import ChevronLeft from "@mui/icons-material/ChevronLeft";
import ChevronRight from "@mui/icons-material/ChevronRight";
import Check from "@mui/icons-material/Check";
import Close from "@mui/icons-material/Close";
import Download from "@mui/icons-material/Download";
import FitScreen from "@mui/icons-material/FitScreen";
import ZoomIn from "@mui/icons-material/ZoomIn";
import ZoomOut from "@mui/icons-material/ZoomOut";
import { TransformComponent, TransformWrapper, type ReactZoomPanPinchRef } from "react-zoom-pan-pinch";
import { usePictures } from "./Pictures";
import { mediaKind, shortLabel, sourceKey, type Picture } from "./pictureData";
import { useFileUrl } from "./studio";
import { mono, quiet } from "./theme";
import { baseName, canLink, carriedTransform, inputDifferences, provenance, type Size, type Transform } from "./viewer";

type Pane = ReactZoomPanPinchRef;
const zoomProps = { minScale: 0.02, maxScale: 16, limitToBounds: false, doubleClick: { disabled: true } } as const;

/** One image in a pan-and-zoom surface. The caller learns each loaded size and every transform change. */
function ZoomImage({ picture, paneRef, missing, onSize, onMissing, onTransform }: {
  picture: Picture; paneRef: Ref<Pane>; missing: boolean;
  onSize: (size: Size) => void; onMissing: () => void; onTransform: (ref: Pane, t: Transform) => void;
}) {
  const fileUrl = useFileUrl();
  if (missing) {
    return <Box role="alert" sx={{ m: "auto", ...quiet }}>File unavailable: {picture.label} <Box component="span" sx={mono}>{picture.path}</Box></Box>;
  }
  return (
    <TransformWrapper ref={paneRef} {...zoomProps} onTransform={onTransform}>
      <TransformComponent wrapperStyle={{ width: "100%", height: "100%" }}>
        <img src={fileUrl(picture.path, "still")} alt={picture.label} draggable={false} style={{ display: "block" }}
          onError={onMissing}
          onLoad={(e) => onSize({ width: e.currentTarget.naturalWidth, height: e.currentTarget.naturalHeight })} />
      </TransformComponent>
    </TransformWrapper>
  );
}

const fit = (pane: Pane | null) => void pane?.fitToView({ animationTime: 0 });
const place = (pane: Pane | null, t: Transform) => void pane?.setTransform(t.positionX, t.positionY, t.scale, 0);

function transformKey(event: KeyboardEvent, pane: Pane | null) {
  if (!pane || event.ctrlKey || event.altKey || event.metaKey) return;
  switch (event.key) {
    case "+":
    case "=": void pane.zoomIn(0.5, 0); break;
    case "-": void pane.zoomOut(0.5, 0); break;
    case "0": fit(pane); break;
    case "1": void pane.centerView(1, 0); break;
    default: {
      if (event.target instanceof HTMLVideoElement) return;
    if (!event.shiftKey || !event.key.startsWith("Arrow")) return;
      const [dx = 0, dy = 0] = { ArrowLeft: [80, 0], ArrowRight: [-80, 0], ArrowUp: [0, 80], ArrowDown: [0, -80] }[event.key] ?? [];
      void pane.panBy(dx, dy, 0);
    }
  }
  event.preventDefault();
}

/** Individual view over one gallery: previous and next, Fit, actual size, zoom, pan and selection. */
export function PictureViewer({ gallery, index, ...rest }: { gallery: Picture[]; index: number; onIndex: (i: number) => void; onClose: () => void }) {
  const picture = gallery[index];
  return picture ? <Viewing picture={picture} gallery={gallery} index={index} {...rest} /> : null;
}

function Viewing({ picture, gallery, index, onIndex, onClose }: { picture: Picture; gallery: Picture[]; index: number; onIndex: (i: number) => void; onClose: () => void }) {
  const {download: fileUrl} = useMediaUrls();
  const image = mediaKind(picture.path, picture.media_type) === "image";
  const { selected, toggle } = usePictures();
  const pane = useRef<Pane | null>(null);
  const transform = useRef<Transform | null>(null);
  const previous = useRef<Size | undefined>(undefined);
  const [size, setSize] = useState<Size>();
  const [missing, setMissing] = useState<string | null>(null);
  const isMissing = missing === picture.path;
  const on = selected.some((s) => sourceKey(s) === sourceKey(picture));

  const loaded = (next: Size) => {
    const carry = carriedTransform(previous.current, next, transform.current);
    previous.current = next;
    setSize(next);
    if (carry === "fit") fit(pane.current); else place(pane.current, carry);
  };
  const go = (i: number) => { if (i >= 0 && i < gallery.length) onIndex(i); };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.target instanceof HTMLVideoElement) return;
    if (!event.shiftKey && !event.ctrlKey && !event.metaKey && !event.altKey &&
        (event.key === "ArrowLeft" || event.key === "ArrowRight")) {
      go(index + (event.key === "ArrowLeft" ? -1 : 1));
      event.preventDefault();
    } else transformKey(event, pane.current);
  };

  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="lg" aria-labelledby="picture-view-title" onKeyDown={onKeyDown}
      slotProps={{ paper: { sx: { height: "90vh" } } }}>
      <DialogTitle id="picture-view-title" sx={{ display: "flex", alignItems: "center", gap: 1, py: 1 }}>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Typography noWrap component="span" sx={{ fontWeight: 600 }}>{picture.label}</Typography>
          <Typography component="div" sx={quiet}>
            {index + 1} of {gallery.length} · {picture.workspace && `workspace ${picture.workspace} · `}{shortLabel(picture)}{image && size && !isMissing ? ` · ${size.width} × ${size.height}` : ""}
          </Typography>
        </Box>
        <IconButton aria-label="Close view" onClick={onClose}><Close /></IconButton>
      </DialogTitle>
      <Stack direction="row" spacing={1} sx={{ px: 2, pb: 1, alignItems: "center", flexWrap: "wrap", rowGap: 1 }}>
        <IconButton aria-label="Previous image" disabled={index === 0} onClick={() => go(index - 1)}><ChevronLeft /></IconButton>
        <IconButton aria-label="Next image" disabled={index === gallery.length - 1} onClick={() => go(index + 1)}><ChevronRight /></IconButton>
        {image && <><IconButton aria-label="Zoom out" onClick={() => void pane.current?.zoomOut(0.5, 0)}><ZoomOut /></IconButton>
        <IconButton aria-label="Zoom in" onClick={() => void pane.current?.zoomIn(0.5, 0)}><ZoomIn /></IconButton>
        <Button startIcon={<FitScreen />} onClick={() => fit(pane.current)}>Fit</Button>
        <Button onClick={() => void pane.current?.centerView(1, 0)}>Actual size</Button></>}
        <Details picture={picture} />
        <Box sx={{ flex: 1 }} />
        <Button aria-pressed={on} variant={on ? "contained" : "outlined"} startIcon={on ? <Check /> : undefined} onClick={() => toggle(picture)}
          title={on ? "Selected. Click to remove it from the selection." : "Add this file to the selection"}>Select</Button>
        <Button component="a" href={fileUrl(picture.path)} download={baseName(picture.path)} startIcon={<Download />} aria-label={`Save original of ${picture.label}`}>Save original</Button>
      </Stack>
      <Box sx={{ flex: 1, minHeight: 0, display: "flex", bgcolor: "background.default", overflow: "hidden" }}>
        <MediaView key={picture.path} picture={picture} active>
        <ZoomImage key={picture.path} picture={picture} paneRef={pane} missing={isMissing}
          onSize={loaded} onMissing={() => setMissing(picture.path)}
          onTransform={(_, t) => { transform.current = t; }} />
        </MediaView>
      </Box>
      <Typography sx={{ ...quiet, px: 2, py: 1 }}>← → navigate{image && " · + − zoom · 0 Fit · 1 actual size · Shift+arrows pan"}</Typography>
    </Dialog>
  );
}

function Details({ picture }: { picture: Picture }) {
  const entries = [
    ...provenance(picture), picture.sampleId, picture.outputId, picture.path,
    ...Object.entries(picture.inputs ?? {}).map(([name, path]) => name + ": " + path),
  ];
  return (
    <Box component="details" sx={{ ...quiet, minWidth: 0, overflowWrap: "anywhere", maxHeight: "16vh", overflow: "auto" }}>
      <summary>Details</summary>
      <Typography sx={{ ...quiet, ...mono }}>{entries.filter(Boolean).join(" · ")}</Typography>
    </Box>
  );
}

/** Side-by-side or two-by-two view of the selected files, with an explicit linked zoom and pan for equal dimensions. */
export function PictureCompare({ pictures, onClose }: { pictures: Picture[]; onClose: () => void }) {
  const [active, setActive] = useState<string>();
  const panes = useRef(new Map<string, Pane>());
  const syncing = useRef(false);
  const [sizes, setSizes] = useState<Record<string, Size>>({});
  const [missing, setMissing] = useState<string[]>([]);
  const [linked, setLinked] = useState(false);
  const equal = canLink(pictures.map((p) => sizes[p.path]));
  const differing = inputDifferences(pictures);
  const recorded = pictures.every((p) => p.inputs !== undefined);

  const follow = async (source: string, t: Transform) => {
    if (!linked || !equal || syncing.current) return;
    syncing.current = true;
    try {
      await Promise.all([...panes.current].filter(([path]) => path !== source).map(([, p]) =>
        p.setTransform(t.positionX, t.positionY, t.scale, 0)));
    } finally {
      syncing.current = false;
    }
  };

  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="xl" aria-labelledby="picture-compare-title" slotProps={{ paper: { sx: { height: "92vh" } } }}>
      <DialogTitle id="picture-compare-title" sx={{ display: "flex", flexWrap:"wrap", alignItems: "center", gap: 1, py: 1 }}>
        <Box sx={{ flex: 1 }}>Compare {pictures.length} files</Box>
        <FormControlLabel disabled={!equal} control={<Switch checked={linked && equal} onChange={(e) => setLinked(e.target.checked)} slotProps={{ input: { "aria-describedby": "compare-linked-note" } }} />} label="Linked zoom and pan" />
        <Typography id="compare-linked-note" sx={{ ...quiet, flexBasis: "100%" }}>
          {equal ? "Every picture is a loaded still of the same size." : "Applies only when every picture is a loaded still of the same dimensions. Movies never enable it."}
        </Typography>
        <Button startIcon={<FitScreen />} onClick={() => panes.current.forEach((p) => fit(p))}>Fit all</Button>
        <IconButton aria-label="Close compare" onClick={onClose}><Close /></IconButton>
      </DialogTitle>
      <Box sx={{ flex: 1, minHeight: 0, display: "grid", gap: 1, p: 1, gridTemplateColumns: pictures.length === 2 ? { xs: "1fr", md: "1fr 1fr" } : "1fr 1fr", gridAutoRows: "minmax(0, 1fr)" }}>
        {pictures.map((picture, i) => {
          const size = sizes[picture.path];
          return (
          <Box key={picture.path} component="section" aria-label={picture.label} aria-describedby="compare-keys"
            tabIndex={size ? 0 : undefined} onKeyDown={event => transformKey(event, panes.current.get(picture.path) ?? null)}
            sx={{ "&:focus-visible": {outline:"2px solid", outlineColor:"primary.main"}, display: "flex", flexDirection: "column", minHeight: 0, minWidth: 0, border: 1, borderColor: "divider", borderRadius: 1 }}>
            <Box sx={{ flex: 1, minHeight: 0, display: "flex", bgcolor: "background.default", overflow: "hidden" }}>
              <MediaView picture={picture} active={active === picture.path} activate={() => setActive(picture.path)}>
              <ZoomImage picture={picture} missing={missing.includes(picture.path)}
                paneRef={(pane) => { if (pane) panes.current.set(picture.path, pane); else panes.current.delete(picture.path); }}
                onSize={(size) => { setSizes((s) => ({ ...s, [picture.path]: size })); fit(panes.current.get(picture.path) ?? null); }}
                onMissing={() => setMissing((m) => [...m, picture.path])}
                onTransform={(_, t) => void follow(picture.path, t)} />
              </MediaView>
            </Box>
            <Box sx={{ p: 1, minHeight: 0, maxHeight: "34%", overflow: "auto", overflowWrap:"anywhere" }}>
              <Typography sx={{ fontWeight: 600 }}>{i + 1}. {picture.label}</Typography>
              <Typography sx={quiet}>
                {[shortLabel(picture), size && `${size.width} × ${size.height}`].filter(Boolean).join(" · ")}
              </Typography>
              {differing.map(({ key, values }) => (
                <Typography key={key} sx={{ ...mono, color: "text.secondary", overflowWrap:"anywhere" }}>{key}: <span title={values[i]}>{values[i] ?? "not recorded"}</span></Typography>
              ))}
              {!recorded && <Typography sx={quiet}>Inputs not recorded for every picture.</Typography>}
              {recorded && differing.length === 0 && <Typography sx={quiet}>No input differences.</Typography>}
              <Details picture={picture} />
            </Box>
          </Box>
          );
        })}
      </Box>
      <Typography id="compare-keys" sx={{ ...quiet, px:2, pb:1 }}>Tab to a picture · + − zoom · Shift+arrows pan · 0 Fit · 1 actual size</Typography>
    </Dialog>
  );
}
