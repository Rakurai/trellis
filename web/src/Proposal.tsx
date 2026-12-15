import { Alert, Box, Button, Typography } from "@mui/material";
import { useState } from "react";
import { ProposalForm } from "./ProposalForm";
import { EvaluationDetail, GraphDetail, Readiness, Summary } from "./ProposalSummary";
import { shortId, useSaveVersion, useVersion, useVersionList, type VersionSummary } from "./proposalQueries";
import { useReferences } from "./References";

const readinessWord = { ready: "Ready", incomplete: "Not ready", unreadable: "Unreadable" } as const;
const listedSource = { agent: "Agent draft", operator: "Your edit" } as const;
const displayedSource = { agent: "Drafted by the Studio Agent", operator: "Saved by you" } as const;

function VersionList({ versions, displayed, onSelect }: { versions: VersionSummary[]; displayed: string | undefined; onSelect: (id: string) => void }) {
  return (
    <Box component="ul" aria-label="Versions" sx={{ listStyle: "none", m: 0, p: 0, display: "flex", flexWrap: "wrap", gap: 1 }}>
      {versions.map((version) => (
        <li key={version.id} style={{ display: "flex", flexDirection: "column", alignItems: "flex-start", gap: 2 }}>
          <Button
            size="small"
            variant={version.id === displayed ? "contained" : "outlined"}
            aria-current={version.id === displayed ? "true" : undefined}
            onClick={() => onSelect(version.id)}
          >
            {`Version ${shortId(version.id)} ${readinessWord[version.readiness.kind]}`}
          </Button>
          <Typography component="span" sx={{ fontSize: 11.5, color: "text.secondary" }}>
            {listedSource[version.source]}
          </Typography>
        </li>
      ))}
    </Box>
  );
}

/** The proposal: its saved versions, the one being displayed, and the form that saves the next. */
export function Proposal() {
  const [selected, setSelected] = useState<string | null>(null);
  const versions = useVersionList();
  const references = useReferences();
  const save = useSaveVersion((version) => setSelected(version.id));
  const [showGraph, setShowGraph] = useState(false);
  const [showEvaluation, setShowEvaluation] = useState(false);
  const [firstLoaded, setFirstLoaded] = useState(false);
  const newest = versions.data?.[0]?.id;
  // The newest version is displayed at first load, when versions exist. Pinning it keeps a refetch from changing the subject of an open draft.
  // A version that arrives later is listed and never selected, so it cannot change what the operator is looking at.
  if (!firstLoaded && versions.data) {
    setFirstLoaded(true);
    if (newest !== undefined) setSelected(newest);
  }
  const displayedId = selected ?? undefined;
  const displayed = useVersion(displayedId);

  return (
    <Box component="section" aria-labelledby="proposal-heading" sx={{ p: 3, display: "flex", flexDirection: "column", gap: 2 }}>
      <Typography id="proposal-heading" component="h2" sx={{ fontSize: 14, fontWeight: 600 }}>
        Proposal
      </Typography>
      {versions.isError && <Alert severity="error">{versions.error.message}</Alert>}
      {displayed.isError && <Alert severity="error">{displayed.error.message}</Alert>}
      {selected === null && newest !== undefined && (
        <Alert severity="info" role="status">{`Version ${shortId(newest)} was just drafted. Open it to review it.`}</Alert>
      )}
      {versions.data?.length === 0 && (
        <Typography color="text.secondary">No proposal yet. Supply a UI-format workflow file to save the first version.</Typography>
      )}
      {versions.data && versions.data.length > 0 && (
        <VersionList
          versions={versions.data}
          displayed={displayedId}
          onSelect={(id) => {
            save.reset();
            setSelected(id);
          }}
        />
      )}
      {displayed.data && (
        <>
          <Typography component="h3" sx={{ fontSize: 16, fontWeight: 600 }}>
            {`Version ${shortId(displayed.data.id)}`}
          </Typography>
          <Typography sx={{ fontSize: 12.5, color: "text.secondary" }}>{displayedSource[displayed.data.source]}</Typography>
          {displayed.data.run_config && <Summary config={displayed.data.run_config} />}
          <Readiness readiness={displayed.data.readiness} />
          <Box sx={{ display: "flex", gap: 1 }}>
            <Button size="small" aria-expanded={showGraph} onClick={() => setShowGraph(!showGraph)}>
              Workflow graph
            </Button>
            <Button size="small" aria-expanded={showEvaluation} onClick={() => setShowEvaluation(!showEvaluation)}>
              Evaluation detail
            </Button>
          </Box>
          {showGraph && <GraphDetail version={displayed.data} />}
          {showEvaluation && <EvaluationDetail version={displayed.data} />}
        </>
      )}
      {save.data && save.data.version.id === displayedId && (
        <Alert severity="success" role="status">
          {save.data.created
            ? `Saved version ${shortId(save.data.version.id)}.`
            : `No change. This is still version ${shortId(save.data.version.id)}.`}
        </Alert>
      )}
      {save.isError && <Alert severity="error">{save.error.message}</Alert>}
      {versions.isSuccess && (displayedId === undefined || displayed.isSuccess) && (
        <ProposalForm
          key={displayed.data?.id ?? "none"}
          version={displayed.data}
          references={references.data ?? []}
          pending={save.isPending}
          onSave={(request) => save.mutate(request)}
        />
      )}
    </Box>
  );
}
