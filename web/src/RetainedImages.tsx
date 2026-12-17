import { Box, Typography } from "@mui/material";
import { sectionLabel } from "./browseStyles";
import type { RetainedImage, RetainedOutput } from "./runQueries";

/** One retained image, or the studio's words for why there is none. Both sides of a comparison use it. */
export function RetainedPicture({ image, alt }: { image: RetainedImage; alt: string }) {
  return image.kind === "available" ? (
    <Box component="img" src={image.url} alt={alt} sx={{ maxWidth: 480, width: "100%", borderRadius: "8px", display: "block" }} />
  ) : (
    <Typography sx={{ fontSize: 13, p: 2, maxWidth: 480, border: "1px dashed #3A3F47", borderRadius: "8px" }}>{image.words}</Typography>
  );
}

/**
 * Every slot of a record, in the wire's order. The replica names the manifest that holds the slot. A slot whose image does not
 * match its record keeps its full slot label, prefixed as an unverified manifest entry so it is not attested as that identity,
 * and its reason stays in the studio's words. Positions key the items, since a producer may state one identity twice.
 * `label` names the list and `side` prefixes each slot's name, so the two sides of a comparison stay distinguishable.
 */
export function Outputs({ outputs, label = "Outputs", side = "" }: { outputs: RetainedOutput[]; label?: string; side?: string }) {
  return (
    <Box component="ul" aria-label={label} sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: "16px", maxWidth: 480 }}>
      {outputs.map((output, position) => {
        const corrupt = output.image.kind === "unavailable" && output.image.reason === "identity_mismatch";
        const slot = `Replica ${output.replica} · node ${output.node} · output ${output.index}`;
        const name = `${side}${corrupt ? `Unverified manifest entry · ${slot}` : slot}`;
        return (
          <Box component="li" key={position}>
            <Typography sx={{ ...sectionLabel, pb: "6px" }}>{`${name} · ${output.result}`}</Typography>
            <RetainedPicture image={output.image} alt={`${name} · ${output.result}`} />
          </Box>
        );
      })}
    </Box>
  );
}
