import { Box, CircularProgress, Typography } from "@mui/material";
import { CardMenu } from "./CardMenu";
import { Disclosure } from "./Disclosure";
import { FailureAlert } from "./FailureBlock";
import { Part } from "./Part";
import { type ExplorationDetail, type RecordCard, short, useExploration } from "./queries";
import { Details } from "./RecordDetails";
import { mono, panel } from "./theme";

type Member = ExplorationDetail["members"][number];
type Condition = NonNullable<ExplorationDetail["target_conditions"]>[number];

const line = { fontSize: 13 } as const;

/** One exploration as one card: its goal and recorded state, and its tries read while the Tries part is open. */
export function ExplorationCard({ card, title, branch, newest }: { card: RecordCard; title: string; branch: string; newest: boolean }) {
  const optimizationId = card.optimization_id ?? "";
  // An applied exploration is a finished piece of work: it opens on request, and nothing names a branch for it.
  const applied = card.state === "applied";
  return (
    <Box component="article" aria-label={title} sx={panel}>
      <Box sx={{ display: "flex", alignItems: "baseline", gap: 1, mb: 1.5 }}>
        <Typography component="h2" sx={{ flex: 1, fontSize: 15, fontWeight: 600, overflowWrap: "anywhere" }}>
          {title}
        </Typography>
        <Typography sx={{ ...mono, color: "text.secondary" }}>{short(card.commit)}</Typography>
        <CardMenu commit={card.commit} title={title} branch={branch} newest={newest} />
      </Box>
      {card.goal && <Typography sx={{ fontSize: 13.5, whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{card.goal}</Typography>}
      {card.state && <Typography sx={{ fontSize: 13.5 }}>{card.state}</Typography>}
      {card.kind === "adoption" && card.selected_commit && <Typography sx={{ fontSize: 13.5 }}>{`Merged result: ${short(card.selected_commit)}`}</Typography>}
      {optimizationId && (
        <Disclosure label="Tries" defaultOpen={!applied}>
          <Tries optimizationId={optimizationId} />
        </Disclosure>
      )}
    </Box>
  );
}

/** A condition as recorded: its text, or the summary, comparator and threshold it names; nothing is invented. */
function conditionLine(condition: Condition): string {
  const id = String(condition.condition_id ?? "");
  const text = condition.text;
  if (typeof text === "string" && text) return `${id}: ${text}`;
  const parts = [condition.summary_id, condition.comparator, condition.threshold].filter((part) => part !== undefined && part !== null).map(String);
  return parts.length > 0 ? `${id}: ${parts.join(" ")}` : id;
}

const scalar = (value: unknown) => ["string", "number", "boolean"].includes(typeof value);

function Tries({ optimizationId }: { optimizationId: string }) {
  const exploration = useExploration(optimizationId, true);
  if (exploration.isPending) return <CircularProgress size={18} aria-label="Loading tries" />;
  if (exploration.isError) return <FailureAlert error={exploration.error} />;
  const { target_conditions: conditions, budget, controls, members, end } = exploration.data;
  const limits = Object.entries(controls ?? {}).filter(([, value]) => scalar(value));
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
      {conditions && conditions.length > 0 && (
        <Part name="Target conditions">
          {conditions.map((condition, position) => <Typography key={position} sx={line}>{conditionLine(condition)}</Typography>)}
        </Part>
      )}
      {(budget !== undefined && budget !== null || limits.length > 0) && (
        <Part name="Limits">
          {budget !== undefined && budget !== null && <Typography sx={line}>{`Budget: ${budget}`}</Typography>}
          {limits.map(([name, value]) => <Typography key={name} sx={line}>{`${name}: ${String(value)}`}</Typography>)}
        </Part>
      )}
      {members.map((member) => <MemberView key={member.commit} member={member} />)}
      {end && (
        <Part name="Search ended">
          {end.stop_reason && <Typography sx={line}>{`Stop reason: ${end.stop_reason}`}</Typography>}
          {end.target_status && <Typography sx={line}>{`Target status: ${end.target_status}`}</Typography>}
          {end.counts && Object.keys(end.counts).length > 0 && (
            <Typography sx={line}>{Object.entries(end.counts).map(([name, count]) => `${name} ${count}`).join(" · ")}</Typography>
          )}
        </Part>
      )}
    </Box>
  );
}

function MemberView({ member }: { member: Member }) {
  if (member.status === "unreadable") {
    const label = `Unreadable card ${short(member.commit ?? "")}`.trim();
    return (
      <Box component="article" aria-label={label} sx={panel}>
        <Typography component="h4" sx={{ fontSize: 14, fontWeight: 600, mb: 0.5 }}>{label}</Typography>
        <Typography sx={{ ...line, overflowWrap: "anywhere" }}>{member.message}</Typography>
      </Box>
    );
  }
  const label = `Try ${member.try_id}`;
  const instruction = member.request?.instruction;
  return (
    <Box component="article" aria-label={label} sx={panel}>
      <Typography component="h4" sx={{ fontSize: 14, fontWeight: 600, mb: 0.5 }}>{label}</Typography>
      {member.status === "abandoned" && <Typography sx={line}>{`Failed stage: ${member.failed_stage}`}</Typography>}
      {member.status === "abandoned" && member.reason && <Typography sx={line}>{`Reason: ${member.reason}`}</Typography>}
      {instruction && <Typography sx={{ ...line, whiteSpace: "pre-wrap" }}>{instruction}</Typography>}
      {member.hypothesis && <Typography sx={line}>{member.hypothesis}</Typography>}
      {member.status === "abandoned" && member.diagnostic && <Typography sx={line}>{`Diagnostic: ${member.diagnostic}`}</Typography>}
      {member.status === "abandoned" && member.lesson && <Typography sx={line}>{`Lesson: ${member.lesson}`}</Typography>}
      {member.status === "try" && member.measurement_status && <Typography sx={line}>{`Measurement: ${member.measurement_status}`}</Typography>}
      {member.status === "try" && (
        <Disclosure label="Details">
          <Details commit={member.commit} />
        </Disclosure>
      )}
    </Box>
  );
}
