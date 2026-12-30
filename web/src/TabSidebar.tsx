import { Box, Button, Chip, IconButton, SvgIcon, Typography } from "@mui/material";
import type { ReactNode } from "react";
import type { Change, StudioProps, Tab } from "./studio";
import { quiet, sectionLabel } from "./theme";

const ICON_CLOSE = "M19 6.41 17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z";
const ICON_BRANCH = "M14 4l2.29 2.29-2.88 2.88 1.42 1.42 2.88-2.88L20 10V4zm-4 0H4v6l2.29-2.29 4.71 4.7V20h2v-8.41l-5.29-5.3z";

/** A short, human line for a change: its summary, the instruction it was commissioned with, or its identity. */
export function changeLabel(change: Change): string {
  const source = change.submission?.source ?? {};
  const text: unknown = change.summary ?? source.instruction ?? (source.kind ? `${String(source.kind)}` : undefined) ?? change.submission?.kind;
  const line = typeof text === "string" ? (text.split("\n")[0] ?? "") : "";
  return line.trim() === "" ? change.id : line.trim();
}

/** What the change is doing or how it ended, without interpreting its phase. */
export function changeStatus(change: Change): { label: string; color: "success" | "error" | "warning" | "default" } {
  if (change.outcome === "completed") return { label: "done", color: "success" };
  if (change.outcome === "failed") return { label: "failed", color: "error" };
  if (change.outcome === "stopped") return { label: "stopped", color: "warning" };
  return { label: "open", color: "default" };
}

function Section({ title, count, children }: { title: string; count?: number; children: ReactNode }) {
  return (
    <Box component="section" aria-label={title} sx={{ display: "flex", flexDirection: "column", gap: "4px", py: 1 }}>
      <Typography sx={{ ...sectionLabel, px: "14px", py: "4px" }}>{count === undefined ? title : `${title} · ${count}`}</Typography>
      {children}
    </Box>
  );
}

/** The left column: this studio's tabs, the whole project's changes to browse from the active tab, and what is happening now. */
export function TabSidebar({
  state,
  act,
  busy,
  tab,
  focus,
  inTab,
  onBrowse,
}: StudioProps & { tab: Tab | null; focus: string | null; inTab: Set<string>; onBrowse: (id: string) => void }) {
  const attempt = (action: string, args?: Record<string, unknown>) => void act(action, args).catch(() => undefined);
  return (
    <Box sx={{ flex: 1, minHeight: 0, overflow: "auto", display: "flex", flexDirection: "column" }}>
      <Section title="Tabs" count={state.tabs.length}>
        {state.tabs.map((listed) => {
          const active = listed.id === state.active;
          return (
            <Box
              key={listed.id}
              sx={{
                mx: "6px",
                display: "flex",
                alignItems: "center",
                borderRadius: "8px",
                bgcolor: active ? "rgba(122,167,255,.14)" : "transparent",
                border: active ? "1px solid rgba(122,167,255,.35)" : "1px solid transparent",
              }}
            >
              <Box
                component="button"
                type="button"
                aria-current={active ? "true" : undefined}
                onClick={() => attempt("select", { tab: listed.id })}
                sx={{ all: "unset", cursor: "pointer", flex: 1, minWidth: 0, px: "8px", py: "7px", display: "flex", flexDirection: "column", gap: "2px" }}
              >
                <Typography noWrap sx={{ fontSize: 13, fontWeight: active ? 650 : 500 }}>
                  {listed.title || "Untitled tab"}
                </Typography>
                <Box sx={{ display: "flex", gap: "4px", flexWrap: "wrap" }}>
                  {listed.pending && <Chip size="small" label="working" color="warning" variant="outlined" sx={{ height: 18, fontSize: 10.5 }} />}
                  {listed.replying && <Chip size="small" label="replying" color="primary" variant="outlined" sx={{ height: 18, fontSize: 10.5 }} />}
                  {listed.draft && <Chip size="small" label="draft" variant="outlined" sx={{ height: 18, fontSize: 10.5 }} />}
                  {listed.failed && <Chip size="small" label="failed tip" color="error" variant="outlined" sx={{ height: 18, fontSize: 10.5 }} />}
                </Box>
              </Box>
              <IconButton size="small" aria-label={`Close ${listed.title || "tab"}`} onClick={() => attempt("close", { tab: listed.id })} sx={{ color: "#9097A1" }}>
                <SvgIcon sx={{ fontSize: 16 }}>
                  <path d={ICON_CLOSE} />
                </SvgIcon>
              </IconButton>
            </Box>
          );
        })}
        <Button size="small" disabled={busy} onClick={() => attempt("open", { tip: null })} sx={{ alignSelf: "flex-start", mx: "10px", textTransform: "none" }}>
          + New tab
        </Button>
      </Section>

      <Section title="Project changes" count={state.changes.length}>
        {state.changes.length === 0 && <Typography sx={{ ...quiet, px: "14px" }}>Nothing yet. Import a workflow to begin.</Typography>}
        {state.changes.map((change) => {
          const status = changeStatus(change);
          const shown = focus === change.id;
          return (
            <Box key={change.id} sx={{ mx: "6px", display: "flex", alignItems: "center", borderRadius: "8px", bgcolor: shown ? "#1C1F24" : "transparent" }}>
              <Box
                component="button"
                type="button"
                title={change.id}
                aria-label={`Browse ${changeLabel(change)}`}
                onClick={() => onBrowse(change.id)}
                sx={{ all: "unset", cursor: "pointer", flex: 1, minWidth: 0, px: "8px", py: "5px", display: "flex", alignItems: "center", gap: "6px" }}
              >
                <Box component="span" sx={{ width: 6, height: 6, borderRadius: "50%", flex: "none", bgcolor: inTab.has(change.id) ? "primary.main" : "transparent", border: "1px solid #3A3F48" }} />
                <Typography noWrap sx={{ fontSize: 12.5, flex: 1, minWidth: 0 }}>
                  {changeLabel(change)}
                </Typography>
                <Chip size="small" label={status.label} color={status.color} variant="outlined" sx={{ height: 18, fontSize: 10.5 }} />
              </Box>
              <IconButton
                size="small"
                aria-label={`Open ${changeLabel(change)} in a new tab`}
                disabled={busy}
                onClick={() => attempt("open", { tip: change.id, from: tab?.id })}
                sx={{ color: "#9097A1" }}
              >
                <SvgIcon sx={{ fontSize: 16 }}>
                  <path d={ICON_BRANCH} />
                </SvgIcon>
              </IconButton>
            </Box>
          );
        })}
      </Section>

      <Section title="Activity" count={state.activity.length}>
        {state.activity.length === 0 && <Typography sx={{ ...quiet, px: "14px" }}>No work in progress.</Typography>}
        {state.activity.map((item, index) => {
          const change = item.change ?? state.changes.find(c=>c.id===item.id||c.runs.some(r=>r.id===item.id)||c.observations.some(o=>o.id===item.id))?.id;
          const label = String(item.label ?? item.title ?? item.message ?? item.kind ?? "Work");
          const phase = [item.state,item.phase,item.id].filter(Boolean).join(" · ");
          return (
            <Box
              key={item.id??index}
              component={change ? "button" : "div"}
              type={change ? "button" : undefined}
              onClick={change ? () => onBrowse(change) : undefined}
              sx={{ all: "unset", cursor: change ? "pointer" : "default", mx: "6px", px: "8px", py: "5px", borderRadius: "8px", display: "flex", flexDirection: "column", gap: "1px", "&:hover": change ? { bgcolor: "#1C1F24" } : undefined }}
            >
              <Typography noWrap sx={{ fontSize: 12.5 }}>
                {label}
              </Typography>
              {phase ? <Typography noWrap sx={{ ...quiet, fontSize: 11.5 }}>{String(phase)}</Typography> : null}
            </Box>
          );
        })}
      </Section>
    </Box>
  );
}
