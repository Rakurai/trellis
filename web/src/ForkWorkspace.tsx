import { Alert, Box, Button, CircularProgress, Link, TextField, Typography } from "@mui/material";
import { type FormEvent, useState } from "react";
import { Link as RouterLink } from "react-router-dom";
import { type ForkView, useFork, useRenameFork, useThread } from "./forkQueries";
import { useMainPresentation } from "./mainPresentation";
import { Readiness, Summary } from "./ProposalSummary";
import { shortId, useVersion, useVersionList } from "./proposalQueries";

const heading = { fontSize: 14, fontWeight: 600, mb: 1 } as const;
const note = { fontSize: 13 } as const;

type Output = ForkView["outputs"][number];

/** The output as the fork inherited it: the retained image, or in words why there is none. */
function OutputSlot({ output }: { output: Output }) {
  return (
    <Box component="figure" aria-label={`Output ${output.index}`} sx={{ m: 0, width: 220 }}>
      {output.state === "available" && (
        <Box component="img" src={output.image_url} alt={`Output ${output.index}`} sx={{ width: "100%", borderRadius: "8px", display: "block" }} />
      )}
      {output.state === "unavailable" && <Typography sx={{ ...note, p: 2, border: "1px dashed", borderRadius: "8px" }}>Image unavailable</Typography>}
      {output.state === "missing" && (
        <Typography sx={{ ...note, p: 2, border: "1px dashed", borderRadius: "8px" }}>Missing. The engine produced no output for this slot.</Typography>
      )}
    </Box>
  );
}

/** The inherited version, read through the fork's own proposal routes. It is shown and never edited here. */
function InheritedVersion({ forkId, versionId }: { forkId: string; versionId: string }) {
  const list = useVersionList(forkId);
  // The fork's own newest version, and nothing until its list has loaded, so the inherited version never flashes.
  const newest = list.isSuccess ? (list.data[0]?.id ?? versionId) : undefined;
  const version = useVersion(newest, forkId);
  return (
    <Box component="section" aria-labelledby="fork-version-heading">
      <Typography id="fork-version-heading" component="h2" sx={heading}>
        Proposal
      </Typography>
      {list.isError && <Alert severity="error">{list.error.message}</Alert>}
      {version.isError && <Alert severity="error">{version.error.message}</Alert>}
      {version.data && (
        <Box sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
          <Typography component="h3" sx={{ fontSize: 16, fontWeight: 600 }}>{`Version ${shortId(version.data.id)}`}</Typography>
          {version.data.run_config && <Summary config={version.data.run_config} />}
          <Readiness readiness={version.data.readiness} />
        </Box>
      )}
    </Box>
  );
}

function Content({ fork }: { fork: ForkView }) {
  const named = useMainPresentation()?.resultName?.(fork.origin.attempt_id);
  return (
    <Box sx={{ flex: 1, minHeight: 0, overflow: "auto", p: 3, display: "flex", flexDirection: "column", gap: 3 }}>
      <Box>
        <Link component={RouterLink} to={fork.origin.link} sx={{ fontSize: 13 }}>
          {`Forked from ${named ?? fork.origin.attempt_id}`}
        </Link>
        <Typography sx={{ ...note, mt: 0.5 }}>{fork.prefix.words}</Typography>
      </Box>
      <InheritedVersion forkId={fork.fork_id} versionId={fork.proposal_version} />
      <Box component="section" aria-labelledby="fork-outputs-heading">
        <Typography id="fork-outputs-heading" component="h2" sx={heading}>
          Outputs
        </Typography>
        {fork.outputs.length === 0 && <Typography sx={note}>The origin result has no outputs.</Typography>}
        <Box sx={{ display: "flex", flexWrap: "wrap", gap: 2 }}>
          {fork.outputs.map((output) => (
            <OutputSlot key={output.slot_id} output={output} />
          ))}
        </Box>
      </Box>
      <Box component="section" aria-labelledby="fork-references-heading">
        <Typography id="fork-references-heading" component="h2" sx={heading}>
          Reference bindings
        </Typography>
        {fork.references.length === 0 && <Typography sx={note}>No references are bound.</Typography>}
        <Box component="ul" aria-label="Reference bindings" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: 0.5 }}>
          {fork.references.map((reference) => (
            <Typography component="li" key={`${reference.slot}/${reference.reference_id}`} sx={note}>
              {`${reference.slot}: ${reference.purpose}`}
              {reference.state === "unavailable" && " (Reference unavailable. Its file is gone and nothing was substituted.)"}
            </Typography>
          ))}
        </Box>
      </Box>
    </Box>
  );
}

/** The title as a heading with a way to change it. The studio trims and judges the title; a refusal keeps the form open. */
function ForkTitle({ fork }: { fork: ForkView }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(fork.title);
  const rename = useRenameFork(fork.fork_id, () => setEditing(false));
  const open = () => {
    rename.reset();
    setText(fork.title);
    setEditing(true);
  };
  const cancel = () => {
    rename.reset();
    setEditing(false);
  };
  const save = (event: FormEvent) => {
    event.preventDefault();
    rename.mutate(text);
  };
  return (
    <>
      <Typography component="h1" noWrap sx={{ fontSize: 19, fontWeight: 650, letterSpacing: "-.01em" }}>
        {fork.title}
      </Typography>
      {!editing && (
        <Button size="small" onClick={open}>
          Rename fork
        </Button>
      )}
      {editing && (
        <Box component="form" onSubmit={save} sx={{ display: "flex", alignItems: "flex-start", gap: 1, flex: 1, minWidth: 0 }}>
          <TextField
            size="small"
            label="Fork title"
            value={text}
            autoFocus
            error={rename.isError}
            helperText={rename.isError ? rename.error.message : undefined}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Escape") cancel();
            }}
            sx={{ flex: 1, minWidth: 0 }}
          />
          <Button type="submit" size="small" variant="contained" disabled={rename.isPending}>
            Save title
          </Button>
          <Button size="small" onClick={cancel}>
            Cancel
          </Button>
        </Box>
      )}
    </>
  );
}

/** The idle fork workspace: its title and status, the origin, and what it inherited. It offers nothing that runs. */
export function ForkMain({ forkId, projectName }: { forkId: string; projectName: string }) {
  const fork = useFork(forkId);
  const Body = useMainPresentation()?.Fork;
  // A composition's body opens together with the conversation beside it, so the two never show one without the other.
  const thread = useThread(forkId, Body !== undefined);
  return (
    <Box component="main" sx={{ flex: "1 1 560px", minWidth: 0, display: "flex", flexDirection: "column", bgcolor: "#16181C" }}>
      {fork.isPending && <CircularProgress aria-label="Loading fork" sx={{ m: 3 }} />}
      {fork.isError && (
        <Box sx={{ p: 3 }}>
          <Typography component="h1" sx={{ fontSize: 19, fontWeight: 650, mb: 1 }}>
            {projectName}
          </Typography>
          <Typography sx={{ mb: 1 }}>{fork.error.message}</Typography>
          <Link component={RouterLink} to="/integration">
            Integration
          </Link>
        </Box>
      )}
      {fork.data && (
        <>
          <Box sx={{ flex: "none", minHeight: 56, px: 3, py: "10px", display: "flex", alignItems: "center", gap: "12px", borderBottom: "1px solid #23262C" }}>
            <ForkTitle fork={fork.data} />
          </Box>
          {Body ? (
            <Box sx={{ flex: 1, minHeight: 0, overflow: "auto" }}>
              {thread.isPending ? <CircularProgress aria-label="Loading fork" sx={{ m: 3 }} /> : <Body fork={fork.data} />}
            </Box>
          ) : (
            <Content fork={fork.data} />
          )}
        </>
      )}
    </Box>
  );
}
