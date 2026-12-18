import { Box, Button, Link, Typography } from "@mui/material";
import { useSyncExternalStore } from "react";
import { Link as RouterLink, useNavigate } from "react-router-dom";
import { AdaptationPlan, CurrentMainReview, SourceFinding } from "../Adaptation";
import { sectionLabel } from "../browseStyles";
import { Disclosure } from "../Disclosure";
import { ExplorationProgress, ExplorationResults, SelectedResult } from "../Exploration";
import { IterationCard } from "../IterationCard";
import { PictureComparison } from "../MainCurrent";
import { card, quiet } from "../MainDraft";
import type { IntegrationPresentation } from "../mainPresentation";
import { budgetWords, EFFECT_NAMES, TOTAL } from "./adapt";
import { type Effect, SCRIPT } from "./explore";
import type { DemoSession } from "./session";
import { useSession } from "./sessionContext";

const roster = (record: { inputs: { role: string; filename: string }[] }) => record.inputs.map(({ role, filename }) => ({ role, filename }));

const WORDS = {
  progress: { running: "Adapting", unit: "candidates", stop: "Stop adaptation" },
  results: {
    label: "Candidates",
    heading: "Candidates",
    empty: "No candidate arrived. Nothing more will run.",
    underway: (number: number, total: number) => `Adapting candidate ${number} of ${total}`,
    grouped: true,
  },
};

/** Where the work stands, in a sentence. */
function summaryOf(state: "running" | "stopped" | "finished", arrived: number): string {
  if (state === "finished") return `All ${TOTAL} candidates arrived. Nothing more will run.`;
  if (state === "stopped") return `Stopped after ${arrived}. The ${arrived === 1 ? "candidate" : "candidates"} that arrived stay${arrived === 1 ? "s" : ""} here; ${TOTAL - arrived} will not run.`;
  return `${TOTAL - arrived} to go. Select a candidate any time; arrivals will not change it.`;
}

/**
 * An Integration in the demo: the finding to adapt beside the Main it would be adapted to, the plan to approve or decline, then the
 * simulated candidates with the one the operator selected and its comparison with that Main. The reusable parts take plain values;
 * this reads them from the session and carries the operator's actions back to it.
 */
function IntegrationBody({ integrationId }: { integrationId: string }) {
  const session = useSession();
  const review = useSyncExternalStore(session.subscribe, () => session.integration(integrationId));
  const finding = useSyncExternalStore(session.subscribe, () => session.findingOf(integrationId));
  const now = useSyncExternalStore(session.subscribe, () => session.mainNow());
  const candidates = useSyncExternalStore(session.subscribe, () => session.adaptedOf(integrationId));
  const results = useSyncExternalStore(session.subscribe, session.results);
  const navigate = useNavigate();
  if (!review || !finding || !now) {
    return (
      <Box sx={{ p: 2.5, display: "flex", flexDirection: "column", gap: 1 }}>
        <Typography sx={quiet}>This integration is not available: the finding it adapts or Main is not there.</Typography>
        <Link component={RouterLink} to="/integration" sx={{ fontSize: 13 }}>
          Back to Main
        </Link>
      </Box>
    );
  }

  const { adaptedTo } = review;
  const started = adaptedTo !== null;
  const moved = now.revision !== review.reviewed;
  const decided = review.declined || review.accepted !== null;
  const editable = session.editable(review);
  const evidence = SCRIPT[finding.index]?.evidence ?? [];
  const roles = now.source.record.inputs.map((input) => input.role);
  const tinted = now.source.record.settings.some((setting) => setting.name === "tint");
  // Once a session is approved and not open to change, the effects shown are the ones it ran with.
  const shownEffects = started && !editable ? review.ran : review.effects;
  const chosenNames = shownEffects.map((effect) => EFFECT_NAMES[effect]);
  const takenAs = started ? adaptedTo + 1 : null;
  const current = started && adaptedTo === now.revision;

  const status = review.accepted !== null
    ? `Accepted: one candidate is now Main revision ${takenAs}. Nothing more will be accepted from this review.`
    : review.declined
      ? "Declined. Main is unchanged; the source and the candidates stay here to inspect, and none can be accepted."
      : !started
        ? `Nothing has run. Approving starts a fresh simulated session on Main revision ${review.reviewed}.`
        : review.state === "running"
          ? `Adapting to Main revision ${adaptedTo}: ${review.arrived} of ${TOTAL} candidates arrived.`
          : current
            ? `Candidates adapted to Main revision ${adaptedTo}. Accept one, or decline.`
            : `Candidates were adapted to Main revision ${adaptedTo} and stay here to inspect. Main is now revision ${now.revision}, so they cannot be accepted; approve again to adapt to it.`;
  const notice = moved && !decided
    ? `Main moved on: this review is of revision ${review.reviewed} and Main is now revision ${now.revision}.${started ? ` The candidates were adapted to revision ${adaptedTo} and cannot be accepted.` : ""} Review again to bring it up to date.`
    : null;

  const plan = (
    <AdaptationPlan
      constraints={[`Keep ${tinted ? "the red tint, " : ""}Main's workflow and its inputs: ${roles.join(" and ")}.`, chosenNames.length === 0 ? "Choose the effect to adapt." : `Adapt only the chosen effect: ${chosenNames.join(" and ")}.`]}
      budget={budgetWords(started && review.state !== "review" && !editable ? adaptedTo : review.reviewed)}
      status={status}
      notice={notice}
      approve={editable ? { label: review.state === "review" ? "Approve adaptation" : "Approve again", disabled: review.effects.length === 0 || moved, onClick: () => session.approveAdaptation(integrationId) } : null}
      reviewAgain={moved && !decided ? { label: "Review again", onClick: () => session.reviewAgain(integrationId) } : null}
      decline={decided ? null : { label: "Decline", onClick: () => session.declineAdaptation(integrationId) }}
    />
  );

  const reference = (
    <Box sx={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: 2, alignItems: "start" }}>
      <SourceFinding
        name={finding.name}
        link={finding.link}
        picture={finding.picture}
        inputs={roster(finding.record)}
        effects={evidence.map((effect) => ({ id: effect, label: EFFECT_NAMES[effect], checked: shownEffects.includes(effect) }))}
        onToggle={(effect, on) => session.chooseEffect(integrationId, effect as Effect, on)}
        locked={!editable}
        compact={started}
      />
      <CurrentMainReview name={`Main revision ${now.revision}`} link={now.link} picture={now.picture} inputs={roster(now.source.record)} kept={tinted ? ["Red tint kept"] : []} compact={started} />
    </Box>
  );

  if (!started) {
    return (
      <Box sx={{ p: 2.5, display: "flex", flexDirection: "column", gap: 2 }}>
        {reference}
        {plan}
      </Box>
    );
  }

  const cards = candidates.map((each) => ({ id: each.id, name: each.name, picture: each.picture, run: each.round, outcome: `Adapted to Main ${each.adaptedTo}`, taken: each.id === review.accepted ? `Accepted as Main revision ${each.adaptedTo + 1}` : undefined }));
  const adaptedToOf = new Map(candidates.map((each) => [each.round, each.adaptedTo]));
  const words = { ...WORDS.results, groupLabel: (round: number) => `Adaptation ${round} · adapted to Main revision ${adaptedToOf.get(round) ?? adaptedTo}` };
  const chosen = candidates.find((each) => each.id === review.selected) ?? null;
  const base = chosen ? results.find((each) => each.id === chosen.parent) : undefined;
  const baseName = chosen ? session.resultName(chosen.parent) : "";
  const underway = review.state === "running" ? { number: review.arrived + 1, run: review.round } : null;
  const chosenTints = chosen?.record.settings.some((setting) => setting.name === "tint") ?? false;
  const chosenRoles = chosen?.record.inputs.map((input) => input.role) ?? [];
  const live = chosen !== null && session.acceptable(integrationId, chosen.id);

  return (
    <Box sx={{ p: 2.5, display: "flex", flexDirection: "column", gap: 2 }}>
      {plan}
      <ExplorationProgress
        state={review.state === "review" ? "stopped" : review.state}
        done={review.arrived}
        total={TOTAL}
        summary={summaryOf(review.state === "review" ? "stopped" : review.state, review.arrived)}
        onStop={() => session.stopAdaptation(integrationId)}
        words={WORDS.progress}
      />
      <Box sx={{ display: "grid", gridTemplateColumns: "minmax(0, 224px) minmax(0, 1fr)", gap: 2, alignItems: "start" }}>
        <ExplorationResults cards={cards} selected={chosen?.id ?? null} onSelect={(id) => session.selectCandidate(integrationId, id)} underway={underway} total={TOTAL} words={words} />
        <Box sx={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
          {chosen && base?.picture ? (
            <>
              <SelectedResult
                status={chosen.id === review.accepted ? `Accepted as Main revision ${chosen.adaptedTo + 1}` : "Selected"}
                parent={{ label: baseName, link: `/main/revisions/${chosen.adaptedTo}` }}
                open={{ label: "Open full result", link: chosen.link }}
                actions={
                  live ? (
                    <Button
                      size="small"
                      variant="contained"
                      onClick={() => {
                        if (session.acceptCandidate(integrationId, chosen.id)) void navigate("/integration");
                      }}
                    >
                      {`Accept as Main revision ${chosen.adaptedTo + 1}`}
                    </Button>
                  ) : undefined
                }
              >
                <Box sx={{ display: "flex", gap: 1.5, mt: 1 }}>
                  <Box component="img" src={chosen.picture} alt="Output 1" sx={{ width: 200, maxWidth: "45%", flex: "none", borderRadius: "7px", display: "block", alignSelf: "flex-start" }} />
                  <Box sx={{ display: "flex", flexDirection: "column", gap: 0.5, minWidth: 0 }}>
                    <Typography component="h3" sx={{ fontSize: 15, fontWeight: 600 }}>
                      {chosen.name}
                    </Typography>
                    <Typography sx={{ fontSize: 12.5, color: "text.secondary" }}>
                      {"Adapts "}
                      <Link component={RouterLink} to={finding.link} sx={{ fontSize: 12.5 }}>
                        {finding.name}
                      </Link>
                    </Typography>
                    {chosen.applied.map((line) => (
                      <Typography key={line} sx={{ fontSize: 13 }}>
                        {line}
                      </Typography>
                    ))}
                    <Typography sx={quiet}>{`Keeps ${chosenTints ? "the red tint and " : ""}${chosenRoles.join(" and ")} as on Main revision ${chosen.adaptedTo}.`}</Typography>
                    {!live && chosen.id !== review.accepted && (
                      <Typography sx={{ ...quiet, color: "warning.main" }}>
                        {review.accepted !== null
                          ? "Another candidate of this review was accepted already; a candidate is accepted once."
                          : review.declined
                            ? "This adaptation was declined, so nothing can be accepted."
                            : chosen.round !== review.round
                              ? `From an earlier adaptation, adapted to Main revision ${chosen.adaptedTo}. It is kept as it was to inspect and cannot be accepted.`
                              : `Adapted to Main revision ${chosen.adaptedTo}, and Main is now revision ${now.revision}: it cannot be accepted.`}
                      </Typography>
                    )}
                  </Box>
                </Box>
                <Disclosure label="Full iteration record">
                  <IterationCard record={chosen.record} identitiesCollapsed imageName="Output in the full record" />
                </Disclosure>
              </SelectedResult>
              <PictureComparison
                label="Comparison"
                earlier={{ src: base.picture, name: `Picture of ${baseName}`, caption: `${baseName}, adapted to` }}
                current={{ src: chosen.picture, name: `Picture of ${chosen.name}`, caption: chosen.name }}
                differences={[...chosen.applied, `The inputs and settings stay as on ${baseName}.`]}
              />
            </>
          ) : (
            <Typography sx={{ ...card, ...quiet }}>Select a candidate to inspect it and compare it with Main.</Typography>
          )}
        </Box>
      </Box>
      {reference}
    </Box>
  );
}

/** The conversation beside an Integration: what it is for and what has to happen before anything runs. It is read-only. */
function IntegrationNotes({ integrationId }: { integrationId: string }) {
  const session = useSession();
  const name = useSyncExternalStore(session.subscribe, () => session.findingOf(integrationId)?.name ?? "a finding");
  return (
    <Box sx={{ flex: 1, minHeight: 0, overflowY: "auto", p: 2, display: "flex", flexDirection: "column", gap: 1.5 }}>
      <Typography sx={{ fontSize: 13 }}>{`This review adapts the effect you choose from “${name}” onto Main as it is now.`}</Typography>
      <Typography sx={quiet}>Nothing runs until you approve the adaptation. Declining changes nothing in Main, and an accepted candidate becomes Main's next revision once.</Typography>
    </Box>
  );
}

/** The sidebar's Integrations, apart from Main and the forks. */
function IntegrationList({ openId }: { openId: string | undefined }) {
  const session = useSession();
  const items = useSyncExternalStore(session.subscribe, () => session.integrationList());
  if (items.length === 0) return null;
  return (
    <>
      <Typography sx={{ ...sectionLabel, p: "10px 10px 6px" }}>Integrations</Typography>
      <Box component="ul" aria-label="Integrations" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: "2px" }}>
        {items.map((item) => (
          <Box component="li" key={item.id}>
            <Link
              component={RouterLink}
              to={item.link}
              aria-current={item.id === openId ? "page" : undefined}
              underline="none"
              sx={{ p: "7px 10px", borderRadius: "7px", display: "flex", flexDirection: "column", bgcolor: item.id === openId ? "#22262D" : "transparent", color: "text.primary" }}
            >
              <Typography noWrap sx={{ fontSize: 13, fontWeight: 600 }}>
                {item.title}
              </Typography>
              <Typography noWrap sx={{ fontSize: 11.5, color: "text.secondary" }}>
                {item.note}
              </Typography>
            </Link>
          </Box>
        ))}
      </Box>
    </>
  );
}

/** Where a Main revision made from an adapted candidate says which finding it came from, beside its source result. */
function RevisionOrigin({ number }: { number: number }) {
  const session = useSession();
  const label = useSyncExternalStore(session.subscribe, () => session.adoption(number)?.label ?? null);
  const link = useSyncExternalStore(session.subscribe, () => session.adoption(number)?.link ?? null);
  if (label === null || link === null) return null;
  return (
    <Typography sx={{ fontSize: 13, mt: 0.5 }}>
      {"Adapted from the finding "}
      <Link component={RouterLink} to={link} sx={{ fontSize: 13 }}>
        {label}
      </Link>
    </Typography>
  );
}

/** How the demo presents Integration reviews. */
export const demoIntegrations = (session: DemoSession): IntegrationPresentation => ({
  title: (integrationId) => session.integrationTitle(integrationId),
  List: IntegrationList,
  Body: IntegrationBody,
  Notes: IntegrationNotes,
  Revision: RevisionOrigin,
});
