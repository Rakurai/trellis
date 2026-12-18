import { Box, Link, Typography } from "@mui/material";
import { Link as RouterLink } from "react-router-dom";
import { ACCENT, card, quiet } from "./MainDraft";

/** One result of the project as the strip lists it. `tag` says where it stands with Main, when that is worth saying. */
export interface ResultItem {
  id: string;
  label: string;
  link: string;
  /** The result's picture, or null for a run that made none. */
  picture: string | null;
  tag: { text: string; accepted: boolean } | null;
}

/** What differs between two results, named by their labels. */
export interface ResultChange {
  earlier: string;
  latest: string;
  differences: string[];
}

/**
 * Every result of the project as a link to its page, and what changed between the last two when given. The result open on its own
 * page is a plain label with no picture, so its picture is not repeated beside the large one.
 */
export function ResultsStrip({ results, current, change }: { results: ResultItem[]; current?: string; change?: ResultChange | null }) {
  if (results.length === 0) return null;
  return (
    <Box component="section" aria-label="Results" sx={{ ...card, p: 1.25, display: "flex", flexDirection: "column", gap: 1, mt: current === undefined ? 0 : 1.5 }}>
      <Box component="ul" aria-label="Results so far" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexWrap: "wrap", gap: 1 }}>
        {results.map((result) => {
          const open = result.id === current;
          return (
            <Box component="li" key={result.id}>
              <Link
                component={RouterLink}
                to={result.link}
                underline="none"
                aria-current={open ? "page" : undefined}
                sx={{
                  display: "flex",
                  alignItems: "center",
                  gap: 1,
                  p: open ? "7px 10px" : "4px 8px 4px 4px",
                  minHeight: 43,
                  borderRadius: "7px",
                  border: `1px solid ${open ? ACCENT : "#2A2E35"}`,
                  bgcolor: open ? "rgba(122,167,255,.08)" : "transparent",
                  color: "text.primary",
                  "&:hover": { bgcolor: "#22262D" },
                }}
              >
                {!open &&
                  (result.picture === null ? (
                    <Box aria-hidden sx={{ width: 56, height: 35, borderRadius: "4px", border: "1px dashed #3A3F47", flex: "none" }} />
                  ) : (
                    <Box component="img" src={result.picture} alt="" sx={{ width: 56, height: 35, objectFit: "cover", borderRadius: "4px", display: "block" }} />
                  ))}
                <Box component="span" sx={{ display: "flex", flexDirection: "column", lineHeight: 1.25 }}>
                  <Box component="span" sx={{ fontSize: 12.5, fontWeight: 600 }}>
                    {result.label}
                  </Box>
                  {result.tag && (
                    <Box component="span" sx={{ fontSize: 11.5, color: result.tag.accepted ? "success.main" : "text.secondary" }}>
                      {result.tag.text}
                    </Box>
                  )}
                </Box>
              </Link>
            </Box>
          );
        })}
      </Box>
      {change && (
        <Typography sx={{ ...quiet, fontSize: 12.5 }}>
          <Box component="span" sx={{ color: "text.primary", fontWeight: 600 }}>{`${change.earlier} and ${change.latest}: `}</Box>
          {change.differences.length === 0 ? "nothing differs" : change.differences.join(" · ")}
        </Typography>
      )}
    </Box>
  );
}
