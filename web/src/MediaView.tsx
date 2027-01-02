import { Box, Button, Typography } from "@mui/material";
import { useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { mediaDetails, temporary, useMediaFacts, useMediaUrls } from "./media";
import { mediaKind, type Picture } from "./pictureData";
import { useFileUrl } from "./studio";

type Preview = { path: string; mediaType?: string; label: string; style?: CSSProperties; onMissing?: () => void };

/** A poster is the only movie resource a tile may request, including on hover. */
export function MediaPreview({ path, mediaType, label, style, onMissing }: Preview) {
  const file = useFileUrl();
  const { poster } = useMediaUrls();
  const kind = mediaKind(path, mediaType);
  const [failed, setFailed] = useState<string>();
  if (kind === "unknown" || failed === path)
    return <span style={style} title={label}>{kind === "video" ? "▶ Movie" : "File"}</span>;
  if (kind === "image")
    return <img src={file(path, "still")} alt={label} loading="lazy" onError={onMissing} style={style} />;
  return <span style={{ display:"inline-block", position:"relative", ...style }}>
    <img loading="lazy" src={poster(path)} alt={label} onError={() => setFailed(path)}
      style={{ ...style, height:"100%", maxWidth:"100%", objectFit:"contain" }} />
    <span aria-hidden style={{ position:"absolute", right:2, bottom:0, background:"#000b", color:"white" }}>▶</span>
  </span>;
}

/** Only one comparison pane mounts a player. Inactive panes remember the last presentation time. */
export function MediaView({ picture, active, activate, children }: {
  picture: Pick<Picture, "path" | "media_type" | "facts" | "label">; active: boolean; activate?: () => void; children: ReactNode;
}) {
  const kind = mediaKind(picture.path, picture.media_type);
  const file = useFileUrl();
  const urls = useMediaUrls();
  const recorded = temporary(picture.facts) ? undefined : picture.facts;
  const inspection = useMediaFacts(kind === "video" && !recorded ? picture.path : undefined);
  const facts = recorded ?? inspection.data;
  const player = useRef<HTMLVideoElement>(null);
  const comparing = activate !== undefined;
  useLayoutEffect(() => {
    if (active && comparing) player.current?.focus();
  }, [active, comparing]);
  const [position, setPosition] = useState(0);
  const [failed, setFailed] = useState(false);
  if (kind === "image") return children;
  const playable = !failed && kind === "video" && facts?.kind === "video" && !facts.issue;
  return <Box sx={{ display:"flex", flexDirection:"column", alignItems:"center", justifyContent:"center", width:"100%", minHeight:0, gap:1 }}>
    {playable && active ?
      <video ref={player} tabIndex={0} muted controls preload="metadata" aria-label={picture.label} src={file(picture.path)} poster={urls.poster(picture.path)}
        style={{ width:"100%", minHeight:0, flex:1, objectFit:"contain" }} onError={() => setFailed(true)}
        onTimeUpdate={event => { setPosition(event.currentTarget.currentTime); }}
        onLoadedMetadata={event => { event.currentTarget.currentTime = position; }} />
      : <Box sx={{ position:"relative", flex:1, minHeight:0, width:"100%", display:"flex" }}>
        <MediaPreview path={picture.path} mediaType={picture.media_type} label={picture.label} style={{ width:"100%", height:"100%", objectFit:"contain" }} />
        {playable && !active && <Button variant="contained" size="small" onClick={activate} aria-label={`Load video: ${picture.label}`}
          sx={{ position:"absolute", left:"50%", bottom:8, transform:"translateX(-50%)" }}>Load video</Button>}
      </Box>}
    {playable && !active && position > 0 && <Typography variant="caption">Paused at {position.toFixed(2)} s · Load video resumes here</Typography>}
    {!playable && <Typography variant="caption">{facts?.reason || (inspection.isFetching ? "Inspecting…" : "Preview unavailable")}</Typography>}
    {(temporary(facts) || inspection.isError || failed) && <Button onClick={() => {
      setFailed(false);
      if (!recorded) void inspection.refetch();
    }}>Retry preview</Button>}
    {facts && <Typography variant="caption">{mediaDetails(facts)}</Typography>}
    {activate && <Button href={urls.download(picture.path)} download>Save original</Button>}
  </Box>;
}
