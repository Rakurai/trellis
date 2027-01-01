import { Box, Button, Typography } from "@mui/material";
import { useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { useMediaFacts, useMediaUrls } from "./media";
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
  picture: Picture; active: boolean; activate?: () => void; children: ReactNode;
}) {
  const kind = mediaKind(picture.path, picture.media_type);
  const file = useFileUrl();
  const urls = useMediaUrls();
  const inspected = useMediaFacts(kind === "video" && !picture.facts ? picture.path : undefined);
  const facts = picture.facts ?? inspected;
  const player = useRef<HTMLVideoElement>(null);
  const comparing = activate !== undefined;
  useLayoutEffect(() => {
    if (active && comparing) player.current?.focus();
  }, [active, comparing]);
  const [position, setPosition] = useState(0);
  const [failed, setFailed] = useState(false);
  if (kind === "image") return children;
  const playable = !failed && kind === "video" && !facts?.issue;
  return <Box sx={{ display:"flex", flexDirection:"column", alignItems:"center", justifyContent:"center", width:"100%", gap:1 }}>
    {playable && active ?
      <video ref={player} tabIndex={0} muted controls preload="metadata" aria-label={picture.label} src={file(picture.path)} poster={urls.poster(picture.path)}
        style={{ width:"100%", minHeight:0, flex:1 }} onError={() => setFailed(true)}
        onTimeUpdate={event => { setPosition(event.currentTarget.currentTime); }}
        onLoadedMetadata={event => { event.currentTarget.currentTime = position; }} />
      : <MediaPreview path={picture.path} mediaType={picture.media_type} label={picture.label} style={{ maxHeight:"60%", maxWidth:"100%" }} />}
    {playable && !active && <Button onClick={activate}>Activate {picture.label}</Button>}
    {playable && !active && position > 0 && <Typography variant="caption">Paused at {position.toFixed(2)} s</Typography>}
    {!playable && <Typography variant="caption">{facts?.reason || "Preview unavailable"}</Typography>}
    {facts && <Typography variant="caption">
      {[facts.duration_seconds != null && facts.duration_seconds.toFixed(2) + " s",
        facts.width && facts.height && facts.width + " × " + facts.height, facts.codec,
        facts.has_audio != null && (facts.has_audio ? "Sound" : "Silent")].filter(Boolean).join(" · ")}
    </Typography>}
    {activate && <Button href={urls.download(picture.path)} download>Save original</Button>}
  </Box>;
}
