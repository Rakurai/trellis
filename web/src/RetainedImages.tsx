import { Box, Typography } from "@mui/material";
import { sectionLabel } from "./browseStyles";
import { missingEvidenceLine } from "./RecordedAttemptDetails";
import type { OutputEvidence, RetainedImage, RetainedOutput } from "./runQueries";

/** One retained image, or the studio's words for why there is none. Both sides of a comparison use it. */
export function RetainedPicture({ image, alt, thumb = false }: { image: RetainedImage; alt: string; thumb?: boolean }) {
  const size = thumb ? THUMB : 480;
  if (image.status !== "available") {
    return <Typography sx={{ fontSize: 13, p: 2, maxWidth: size, border: "1px dashed #3A3F47", borderRadius: "8px" }}>{image.message}</Typography>;
  }
  const picture = <Box component="img" src={image.url} alt={alt} sx={{ maxWidth: size, width: "100%", borderRadius: "8px", display: "block" }} />;
  // A thumbnail is a way in to the full image, which opens as it was retained.
  return thumb ? (
    <Box component="a" href={image.url} target="_blank" rel="noopener noreferrer" sx={{ display: "block", maxWidth: size }}>
      {picture}
    </Box>
  ) : (
    picture
  );
}

const evidenceText = { fontSize: 12.5, color: "text.secondary", whiteSpace: "pre-wrap", overflowWrap: "anywhere" } as const;

/**
 * What the manifest records for one slot, as ordinary text: scores, checks, detections, missing evidence and the recorded error. Each part appears
 * only where the record has it, and none depends on the slot's image. The lines sit in a labeled group, so the surrounding
 * output list keeps one list item per slot.
 */
export function OutputEvidenceDetails({ evidence, label }: { evidence: OutputEvidence; label: string }) {
  const scores = evidence.scores ? Object.entries(evidence.scores) : [];
  const detections = evidence.detections ? Object.entries(evidence.detections) : [];
  const missing = evidence.missing_evidence ?? [];
  if (scores.length === 0 && evidence.checks.length === 0 && detections.length === 0 && missing.length === 0 && evidence.error === null) return null;
  return (
    <Box role="group" aria-label={`Recorded evidence · ${label}`} sx={{ mt: 0.5 }}>
      {scores.map(([axis, value]) => (
        <Typography component="p" key={`score ${axis}`} sx={{ ...evidenceText, m: 0 }}>{`Score ${axis}: ${value}`}</Typography>
      ))}
      {evidence.checks.map((check, position) => (
        <Typography component="p" key={`check ${position}`} sx={{ ...evidenceText, m: 0 }}>
          {`Check ${check.name}: ${check.status}${check.reason === null || check.reason === undefined ? "" : ` (${check.reason})`}`}
        </Typography>
      ))}
      {detections.map(([element, verdict]) => (
        <Typography component="p" key={`detection ${element}`} sx={{ ...evidenceText, m: 0 }}>{`Detection ${element}: ${verdict}`}</Typography>
      ))}
      {missing.map((entry, position) => (
        <Typography component="p" key={`missing ${position}`} sx={{ ...evidenceText, m: 0 }}>{missingEvidenceLine(entry)}</Typography>
      ))}
      {evidence.error !== null && <Typography component="p" sx={{ ...evidenceText, m: 0 }}>{`Error: ${evidence.error}`}</Typography>}
    </Box>
  );
}

/** The figure size of the studio's run view (mockup R2Mid): a comparison sets its two sides' pictures at this width, side by side. */
const THUMB = 256;

/**
 * Every slot of a record, in the wire's order. The replica names the manifest that holds the slot. A slot whose image does not
 * match its record keeps its full slot label, prefixed as an unverified manifest entry so it is not attested as that identity,
 * and its reason stays in the studio's words. Positions key the items, since a producer may state one identity twice.
 * `label` names the list and `side` prefixes each slot's name, so the two sides of a comparison stay distinguishable.
 */
export function Outputs({ outputs, label = "Outputs", side = "", thumb = false }: { outputs: RetainedOutput[]; label?: string; side?: string; thumb?: boolean }) {
  return (
    <Box
      component="ul"
      aria-label={label}
      sx={
        thumb
          ? { m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "row", flexWrap: "wrap", gap: "16px", alignItems: "flex-start" }
          : { m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: "16px", maxWidth: 480 }
      }
    >
      {outputs.map((output, position) => {
        const corrupt = output.image.status === "unavailable" && output.image.reason === "identity_mismatch";
        const slot = `Replica ${output.replica} · node ${output.node} · output ${output.index}`;
        const name = `${side}${corrupt ? `Unverified manifest entry · ${slot}` : slot}`;
        return (
          <Box component="li" key={position} sx={thumb ? { width: THUMB, maxWidth: "100%" } : undefined}>
            <Typography sx={{ ...sectionLabel, pb: "6px" }}>{`${name} · ${output.result}`}</Typography>
            <RetainedPicture image={output.image} alt={`${name} · ${output.result}`} thumb={thumb} />
            <OutputEvidenceDetails evidence={output.evidence} label={name} />
          </Box>
        );
      })}
    </Box>
  );
}
