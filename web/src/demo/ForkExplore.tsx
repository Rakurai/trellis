import { Box, Button, Typography } from "@mui/material";
import { useSyncExternalStore } from "react";
import { useNavigate } from "react-router-dom";
import { CompareWith, ExplorationBrief, ExplorationProgress, ExplorationResults, SelectedResult, StartingPoint } from "../Exploration";
import { Disclosure } from "../Disclosure";
import type { ForkView } from "../forkQueries";
import { IterationCard } from "../IterationCard";
import { PictureComparison } from "../MainCurrent";
import { card, quiet } from "../MainDraft";
import { ALLOWED, BUDGET, MEASUREMENTS, outcomeWords, RUNS, SCRIPT } from "./explore";
import { useSession } from "./sessionContext";

const START = "start";

/** The inputs a record was made from, by the role each played. */
const inputsOf = (roles: string[]) => (roles.length === 0 ? ["None recorded"] : roles);

/** The words for where the exploration stands, with what remains. */
function summaryOf(state: "running" | "stopped" | "finished", arrived: number): string {
  const remaining = SCRIPT.length - arrived;
  if (state === "finished") return `All ${SCRIPT.length} iterations arrived in ${RUNS.length} runs. Nothing more will run.`;
  if (state === "stopped") return `Stopped after ${arrived}. The ${arrived === 1 ? "iteration" : "iterations"} that arrived ${arrived === 1 ? "is" : "are"} kept; ${remaining} will not run.`;
  const run = SCRIPT[arrived]?.run ?? RUNS.length;
  return `Run ${run} of ${RUNS.length} · ${remaining} to go. Select an iteration any time; arrivals will not change it.`;
}

/**
 * A fork's body in the demo: the starting picture and the origin's own record, the brief to approve, then the scripted exploration
 * arriving in runs beside the iteration the operator selected and what it is compared with. The reusable parts take plain values;
 * this reads them from the session and carries the operator's actions back to it.
 */
export function ForkExplore({ fork }: { fork: ForkView }) {
  const session = useSession();
  const navigate = useNavigate();
  const forkId = fork.fork_id;
  const exploration = useSyncExternalStore(session.subscribe, () => session.exploration(forkId));
  const arrived = useSyncExternalStore(session.subscribe, () => session.exploredOf(forkId));
  const record = useSyncExternalStore(session.subscribe, () => session.record(fork.origin.attempt_id));
  const origin = { label: session.resultName(fork.origin.attempt_id), link: fork.origin.link };
  const start = record?.output.state === "retained" ? record.output.url : null;
  if (!record || start === null) return <Typography sx={{ p: 2.5, ...quiet }}>The picture this fork began from is not available.</Typography>;

  const startingPoint = <StartingPoint picture={start} origin={origin} note={exploration.state === "brief" ? "Idle: nothing has run." : "The picture every iteration is compared with."} />;
  const originCard = <IterationCard record={record} identitiesCollapsed imageName="Output of the starting result" />;

  if (exploration.state === "brief") {
    return (
      <Box sx={{ p: 2.5, display: "flex", flexDirection: "column", gap: 2 }}>
        <Box sx={{ display: "grid", gridTemplateColumns: "minmax(0, 336px) minmax(0, 1fr)", gap: 2, alignItems: "start" }}>
          {startingPoint}
          <ExplorationBrief
            goal={exploration.goal}
            onGoal={(text) => session.setGoal(forkId, text)}
            inputs={inputsOf(record.inputs.map((input) => input.role))}
            allowed={ALLOWED}
            baseline={`${origin.label}'s picture, already made. No new render is needed.`}
            budget={BUDGET}
            measurement={{ value: exploration.measure, choices: MEASUREMENTS, onChange: (value) => session.setMeasure(forkId, value) }}
            note="A demo scenario: nothing is rendered or sent, and the scores are scripted."
            onApprove={() => session.approveExploration(forkId)}
          />
        </Box>
        <Box component="section" aria-label="Starting point" sx={{ ...card, p: 1.5 }}>
          <Typography component="h2" sx={{ fontSize: 13.5, fontWeight: 600 }}>
            Inputs and settings it starts from
          </Typography>
          {originCard}
        </Box>
      </Box>
    );
  }

  const cards = arrived.map((each) => ({ id: each.id, name: each.name, picture: each.picture, run: each.run, outcome: outcomeWords(each.record) }));
  const chosen = arrived.find((each) => each.id === exploration.selected) ?? null;
  const other = arrived.find((each) => each.id === exploration.compare && each.id !== chosen?.id) ?? null;
  const running = exploration.state === "running";
  const underway = running ? { number: exploration.arrived + 1, run: SCRIPT[exploration.arrived]?.run ?? 1 } : null;
  const parent = chosen ? (arrived.find((each) => each.id === chosen.parent)?.name ?? origin.label) : "";
  const parentLink = chosen ? (arrived.find((each) => each.id === chosen.parent)?.link ?? origin.link) : "";

  return (
    <Box sx={{ p: 2.5, display: "flex", flexDirection: "column", gap: 2 }}>
      <ExplorationProgress state={exploration.state} done={exploration.arrived} total={SCRIPT.length} summary={summaryOf(exploration.state, exploration.arrived)} onStop={() => session.stopExploration(forkId)} />
      <Box sx={{ display: "grid", gridTemplateColumns: "minmax(0, 252px) minmax(0, 1fr)", gap: 2, alignItems: "start" }}>
        <ExplorationResults cards={cards} selected={chosen?.id ?? null} onSelect={(id) => session.select(forkId, id)} underway={underway} total={SCRIPT.length} />
        <Box sx={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
          {chosen ? (
            <>
              <SelectedResult
                status="Selected"
                parent={{ label: parent, link: parentLink }}
                open={{ label: "Open full result", link: chosen.link }}
                actions={
                  <Button
                    size="small"
                    variant="outlined"
                    onClick={() => {
                      const link = session.openIntegration(chosen.id);
                      if (link) void navigate(link);
                    }}
                  >
                    Adapt on current Main
                  </Button>
                }
              >
                <IterationCard record={chosen.record} identitiesCollapsed imageName="Output 1" />
              </SelectedResult>
              <PictureComparison
                label="Comparison"
                earlier={{ src: other?.picture ?? start, name: other ? `Picture of ${other.name}` : "Starting picture in the comparison", caption: other ? `${other.name}, run ${other.run}` : `Starting picture · ${origin.label}` }}
                current={{ src: chosen.picture, name: `Picture of ${chosen.name}`, caption: `${chosen.name}, run ${chosen.run}` }}
                differences={other ? [`${other.name}: ${other.record.changes.applied.map((each) => each.label).join("; ")}`, `${chosen.name}: ${chosen.record.changes.applied.map((each) => each.label).join("; ")}`] : chosen.record.changes.applied.map((each) => each.label)}
                control={
                  <CompareWith
                    value={other?.id ?? START}
                    choices={[{ value: START, label: "Starting picture" }, ...arrived.filter((each) => each.id !== chosen.id).map((each) => ({ value: each.id, label: each.name }))]}
                    onChange={(value) => session.compareWith(forkId, value === START ? null : value)}
                  />
                }
              />
            </>
          ) : (
            <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
              {startingPoint}
              <Typography sx={quiet}>Select an iteration to inspect it and compare it with this picture or another iteration.</Typography>
            </Box>
          )}
          <Disclosure label="Inputs and settings it started from">{originCard}</Disclosure>
        </Box>
      </Box>
    </Box>
  );
}
