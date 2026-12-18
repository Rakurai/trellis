import { Box, Chip, Link, Typography } from "@mui/material";
import type { ReactNode } from "react";
import { Link as RouterLink } from "react-router-dom";
import { Disclosure } from "./Disclosure";
import { card, quiet } from "./MainDraft";

/*
 * What Main holds now, and how it differs from its parent: the current revision's picture shown large with the revision and
 * what changed, and the parent's picture beside the current one with the actual differences on request. They take concrete values
 * and know nothing of where a revision or its pictures come from.
 */

/** Somewhere to go: the words for it and its address. */
export interface Place {
  label: string;
  link: string;
}

/** The current revision of Main: its picture large, with the revision, what changed to make it and the result it came from. */
export function CurrentMain({
  name,
  link,
  picture,
  context,
  source,
}: {
  /** The revision in words, such as "Main revision 2"; it also names the picture. */
  name: string;
  /** The revision's own address. */
  link: string;
  picture: string;
  /** What changed to make this revision, in the words the change was reviewed with. */
  context: string[];
  source: Place | null;
}) {
  return (
    <Box component="figure" sx={{ ...card, m: 0, p: 1, display: "flex", flexDirection: "column", gap: 1 }}>
      <Box component="img" src={picture} alt={name} sx={{ width: "100%", borderRadius: "7px", display: "block", bgcolor: "#101114" }} />
      <Box component="figcaption" sx={{ display: "flex", flexDirection: "column", gap: 0.5, px: 0.5, pb: 0.5 }}>
        <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap" }}>
          <Link component={RouterLink} to={link} underline="hover" sx={{ fontSize: 14, fontWeight: 600, color: "text.primary" }}>
            {name}
          </Link>
          <Chip label="Current" size="small" sx={{ height: 20, fontSize: 11, color: "success.main", bgcolor: "rgba(107,214,168,.14)", border: "1px solid rgba(107,214,168,.35)" }} />
          {source && (
            <Link component={RouterLink} to={source.link} sx={{ fontSize: 12.5, ml: "auto" }}>
              {`From ${source.label}`}
            </Link>
          )}
        </Box>
        {context.map((line) => (
          <Typography key={line} sx={{ ...quiet, fontSize: 12.5 }}>
            {line}
          </Typography>
        ))}
      </Box>
    </Box>
  );
}

/** One of the two pictures being compared: the picture itself and the words that say which it is. */
export interface ComparedPicture {
  src: string;
  /** Names the picture. */
  name: string;
  /** The line beneath it. */
  caption: string;
}

function Side({ picture }: { picture: ComparedPicture }) {
  return (
    <Box component="figure" sx={{ m: 0, flex: "1 1 0", minWidth: 0, display: "flex", flexDirection: "column", gap: 0.5 }}>
      <Box component="img" src={picture.src} alt={picture.name} sx={{ width: "100%", borderRadius: "6px", display: "block", bgcolor: "#101114" }} />
      <Typography component="figcaption" sx={{ ...quiet, fontSize: 12 }}>
        {picture.caption}
      </Typography>
    </Box>
  );
}

/** Two pictures side by side, the earlier first, with what actually differs between them on request. `label` says what they are compared with, and names the region. */
export function PictureComparison({
  label,
  earlier,
  current,
  differences,
  control,
}: {
  label: string;
  earlier: ComparedPicture;
  current: ComparedPicture;
  differences: string[];
  /** A way to change what the comparison is with, shown beside its heading. */
  control?: ReactNode;
}) {
  return (
    <Box component="section" aria-label={label} sx={{ ...card, p: 1.5 }}>
      <Box sx={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 1, mb: 1 }}>
        <Typography component="h3" sx={{ fontSize: 13.5, fontWeight: 600 }}>
          {label}
        </Typography>
        {control}
      </Box>
      <Box sx={{ display: "flex", gap: 1.5 }}>
        <Side picture={earlier} />
        <Side picture={current} />
      </Box>
      <Disclosure label="What differs">
        {differences.length === 0 ? (
          <Typography sx={quiet}>Nothing differs in the recorded inputs, settings or picture changes.</Typography>
        ) : (
          <Box component="ul" aria-label="Differences" sx={{ m: 0, pl: 2 }}>
            {differences.map((difference) => (
              <Typography component="li" key={difference} sx={{ fontSize: 12.5 }}>
                {difference}
              </Typography>
            ))}
          </Box>
        )}
      </Disclosure>
    </Box>
  );
}
