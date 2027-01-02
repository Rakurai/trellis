import { useState } from "react";
import { Alert, Box, Button, Chip, Typography } from "@mui/material";
import type { Schema } from "./studio";
import { EvidenceCard } from "./EvidenceCard";
import { changeLabel } from "./TabSidebar";
import { Report, TrialDetails, statusOf } from "./ExplorationReport";
import { MandateForm, type Props } from "./MandateForm";
import { str } from "./EditFields";
import { panel, quiet } from "./theme";

/** One try of a group: its change with the ordinary evidence card, adoption and a way to locate it. */
function GroupTryRow({
  props,
  group,
  attempt,
  expanded,
  onLocate,
}: {
  props: Props;
  group: Schema["ExplorationGroup"];
  attempt: Schema["GroupTry"];
  expanded: boolean;
  onLocate: () => void;
}) {
  const { number, change: id, linked } = attempt;
  const { state, act, busy, tab } = props;
  const change = state.changes.find((each) => each.id === id);
  const chosen = group.adopted === id;
  const record = state.optimus?.records.find((each) => each.id === group.search);
  const trial = record?.tries?.find((each) => each.number === number);
  const active = state.optimus?.activity?.find((item) => item.id === group.search);
  const live = Boolean(active);

  const [failure, setFailure] = useState<string | null>(null);
  const perform = async (action: "adopt" | "open") => {
    setFailure(null);
    try {
      if (action === "adopt") await act("adopt", { id: group.search, tab: tab.id, change: id });
      else await act("open", { tip: id, from: tab.id });
    } catch (error) {
      setFailure(error instanceof Error ? error.message : "The action failed.");
    }
  };
  return (
    <Box
      tabIndex={-1}
      id={linked ? undefined : `change-${id}`}
      sx={{
        p: 1,
        border: 1,
        borderColor: chosen ? "primary.main" : "divider",
        borderRadius: 1,
        display: "flex",
        flexDirection: "column",
        gap: 0.5,
      }}
    >
      <Box sx={{ display: "flex", gap: 1, alignItems: "center", flexWrap: "wrap" }}>
        <Typography sx={{ fontWeight: 600 }}>{`Try ${number}`}</Typography>
        {chosen && <Chip size="small" color="primary" label="Adopted" />}
        {linked && !chosen && (
          <Typography noWrap sx={quiet}>
            {change ? changeLabel(change) : id}
          </Typography>
        )}
        <Box sx={{ flex: 1 }} />
        {linked && <Chip size="small" label="Linked result" />}
        <Button size="small" color="inherit" disabled={busy || !change?.eligible} onClick={() => perform("open")}>
          {`New branch from try ${number}`}
        </Button>
        <Button size="small" color="inherit" onClick={onLocate}>{`Locate try ${number}`}</Button>
        {!live &&
          group.finished &&
          !group.adopted &&
          !group.dismissed &&
          change?.eligible &&
          change.outcome === "completed" && (
            <Button size="small" variant="outlined" disabled={busy} onClick={() => perform("adopt")}>
              {`Adopt try ${number}`}
            </Button>
          )}
      </Box>
      {failure && (
        <Typography role="alert" color="error" variant="caption">
          {failure}
        </Typography>
      )}
      {!change && <Typography sx={quiet}>This change is not listed yet. Its details appear when it is.</Typography>}
      {change && (!linked || chosen) && (
        <EvidenceCard state={state} act={act} busy={busy} saveDraft={props.saveDraft} change={change} tab={tab} />
      )}
      {trial && record && expanded && (
        <TrialDetails
          each={trial}
          change={change}
          status={statusOf(trial, record, active)}
          rubric={trial.rubric ?? record.mandate.rubric}
        />
      )}
    </Box>
  );
}

/** One exploration group inline in its branch: tries oldest first, collapsed to the choice once adopted or dismissed. */
export function ExplorationCard({
  state,
  act,
  busy,
  saveDraft,
  tab,
  group,
  target,
  onJump,
}: Props & { target?: string | null; group: Schema["ExplorationGroup"]; onJump: (id: string) => void }) {
  const decided = Boolean(group.adopted) || group.dismissed;
  const [showAll, setExpanded] = useState(false);
  const expanded = !decided || showAll;
  if (!expanded && target && group.tries.some((each) => !each.linked && each.change === target)) setExpanded(true);
  const [failure, setFailure] = useState<string | null>(null);
  const live = state.optimus?.activity?.find((each) => each.id === group.search);
  const report = state.optimus?.records.find((each) => each.id === group.search);
  const stopping = live?.state === "stopping";
  const props: Props = { state, act, busy, saveDraft, tab };
  // Refused attempts have no change, so the report's numbering orders them among the linked ones.
  const numbers = [
    ...new Set([...group.tries.map((each) => each.number), ...(report?.tries ?? []).map((each) => each.number)]),
  ].sort((a, b) => a - b);
  const visible = expanded
    ? numbers
    : group.tries.filter((each) => each.change === group.adopted).map((each) => each.number);
  const [reusing, setReusing] = useState(false);
  const reusable = Boolean(
    (report?.ended_at || report?.phase === "interrupted") && !live && state.optimus?.description,
  );
  const decide = async (action: "dismiss" | "stop_search") => {
    setFailure(null);
    try {
      if (action === "dismiss") await act("dismiss", { id: group.search, tab: tab.id });
      else await act("stop_search", { id: group.search });
    } catch (error) {
      setFailure(error instanceof Error ? error.message : "The action failed.");
    }
  };
  const locate = (id: string) => {
    setExpanded(true);
    onJump(id);
  };
  const canAdopt = group.tries.some(attempt =>
    state.changes.some(change => change.id === attempt.change && change.eligible && change.outcome === "completed")
  );
  const adopted = group.tries.find((each) => each.change === group.adopted);
  const count = `${numbers.length} ${numbers.length === 1 ? "try" : "tries"}`;
  return (
    <Box
      component="section"
      aria-label={`Exploration ${group.search}`}
      sx={{ ...panel, display: "flex", flexDirection: "column", gap: 1, py: 1.25 }}
    >
      <Box sx={{ display: "flex", gap: 1, alignItems: "center", flexWrap: "wrap" }}>
        <Typography noWrap title={report?.mandate.goal} sx={{ fontWeight: 600, maxWidth: "100%" }}>
          {report?.mandate.goal || `Exploration ${group.search}`}
        </Typography>
        {live && (
          <Chip size="small" color="primary" label={`${str(live.state)}${live.phase ? ` · ${str(live.phase)}` : ""}`} />
        )}
        <Chip
          size="small"
          variant="outlined"
          label={
            group.dismissed
              ? "Dismissed"
              : adopted
                ? `Adopted try ${adopted.number}`
                : group.adopted
                  ? "Adopted"
                  : group.finished
                    ? "Choose a result"
                    : "Awaiting completion"
          }
        />
        <Typography sx={quiet}>{count}</Typography>
        <Box sx={{ flex: 1 }} />
        {decided && (
          <Button size="small" color="inherit" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
            {expanded ? "Collapse" : `Show ${count}`}
          </Button>
        )}
        {reusable && expanded && !reusing && (
          <Button size="small" color="inherit" variant="outlined" disabled={busy} onClick={() => setReusing(true)}>
            New exploration from these settings
          </Button>
        )}
        {live && !stopping && (
          <Button size="small" color="warning" variant="outlined" onClick={() => decide("stop_search")}>
            Stop
          </Button>
        )}
        {stopping && (
          <Button size="small" color="warning" variant="outlined" disabled>
            Stopping…
          </Button>
        )}
        {!decided && !live && group.finished && (
          <Button size="small" color="inherit" disabled={busy} onClick={() => decide("dismiss")}>
            Dismiss
          </Button>
        )}
      </Box>
      {failure && (
        <Typography role="alert" color="error" variant="caption">
          {failure}
        </Typography>
      )}
      {!decided && !live && group.finished && (
        <Typography sx={quiet}>
          Drafting is paused. {canAdopt ? "Adopt a completed try or dismiss" : "Dismiss"} to continue
          {canAdopt ? ". Dismissing returns to the previous basis." : " from the previous basis."} The tries stay available.
        </Typography>
      )}
      {group.dismissed && !expanded && (
        <Typography sx={quiet}>
          Dismissed. Work continues from the basis before this search. The tries stay inspectable.
        </Typography>
      )}
      {group.dismissed &&
        !expanded &&
        group.tries.map((each) => (
          <Button
            key={each.number}
            size="small"
            color="inherit"
            sx={{ alignSelf: "flex-start" }}
            onClick={() => locate(each.change)}
          >{`Try ${each.number} · ${each.change}`}</Button>
        ))}
      {group.adopted && !adopted && !expanded && <Typography sx={quiet}>{`Adopted ${group.adopted}`}</Typography>}
      {!report && <Typography sx={quiet}>Report detail is unavailable until Optimus can be read again.</Typography>}
      {reusing && report && (
        <Box sx={{ ...panel, py: 1.25 }}>
          <MandateForm {...props} initial={report.mandate} onDone={() => setReusing(false)} />
        </Box>
      )}
      {visible.map((number) => {
        const attempt = group.tries.find((each) => each.number === number);
        const trial = report?.tries?.find((each) => each.number === number);
        if (attempt)
          return (
            <GroupTryRow
              key={`${number}-${attempt.change === group.adopted}`}
              expanded={expanded}
              props={props}
              group={group}
              attempt={attempt}
              onLocate={() => locate(attempt.change)}
            />
          );
        // Refused, or not yet linked: no change card exists, so the record alone describes it.
        return trial && report ? (
          <Box
            key={number}
            component="section"
            aria-label={`Try ${number}`}
            sx={{ p: 1, border: 1, borderColor: "divider", borderRadius: 1 }}
          >
            <Typography sx={{ fontWeight: 600 }}>{`Try ${number}`}</Typography>
            <TrialDetails
              each={trial}
              change={state.changes.find((each) => each.id === trial.change)}
              status={statusOf(trial, report, live)}
              rubric={trial.rubric ?? report.mandate.rubric}
            />
          </Box>
        ) : null;
      })}
      {report && expanded && <Report record={report} live={live} />}
      {group.follow_up && <Typography sx={quiet}>{`Continued as ${group.follow_up}`}</Typography>}
    </Box>
  );
}

/** T6: a compact Explore launcher. Searches themselves appear inline in their branch as exploration cards. */
export function Experiments(props: Props & { open?: boolean; startAt?: string; onClose?: () => void }) {
  const optimus = props.state.optimus;
  const [creating, setCreating] = useState(false);
  if (!optimus) return null;
  const problemText = typeof optimus.error === "string" ? optimus.error : null;
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
      {problemText && (
        <Alert severity="warning">
          {optimus.stale ? `Showing the last known explorations; they may be out of date. ${problemText}` : problemText}
        </Alert>
      )}
      {(props.open ?? creating) ? (
        <Box sx={{ ...panel, py: 1.25 }}>
          <MandateForm {...props} onDone={props.onClose ?? (() => setCreating(false))} />
        </Box>
      ) : (
        props.open === undefined && optimus.description && (
          <Box>
            <Button
              size="small"
              variant="outlined"
              color="inherit"
              disabled={props.busy}
              onClick={() => setCreating(true)}
            >
              Explore
            </Button>
          </Box>
        )
      )}
    </Box>
  );
}
