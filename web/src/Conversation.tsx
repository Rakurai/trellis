import { Alert, Box, Button, Link, TextField, Typography } from "@mui/material";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useLayoutEffect, useRef, useState } from "react";
import { Link as RouterLink } from "react-router-dom";
import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";
import type { components } from "./api/schema";
import { forkThreadKey, threadKey } from "./forkQueries";
import { useMainPresentation } from "./mainPresentation";
import { readinessWord, shortId, useVersionList } from "./proposalQueries";

type Entry = components["schemas"]["ThreadView"]["entries"][number] | components["schemas"]["ForkThreadView"]["entries"][number];
type DividerEntry = components["schemas"]["ForkDividerEntry"];
type AgentEntry = components["schemas"]["AgentEntry"];
type Note = AgentEntry["notes"][number];

const muted = { fontSize: 12, color: "#9097A1" } as const;
const stateWords: Partial<Record<AgentEntry["state"], string>> = {
  stopping: "Stopping",
  stopped: "Stopped",
  partial: "Incomplete",
};

const inFlight = (entry: Entry): entry is AgentEntry =>
  entry.kind === "agent" && (entry.state === "streaming" || entry.state === "stopping");

/**
 * The Integration thread as the studio stores it, with a composer, or the thread of the fork `forkId` names, which has
 * the same composer and no approve or run control. The workspace's project event stream refetches the stored thread
 * when it reports a new revision, so a dropped stream converges on reconnect.
 */
export function ConversationThread({ onOpenVersion, forkId }: { onOpenVersion: (versionId: string) => void; forkId?: string }) {
  const api = useApi();
  const queries = useQueryClient();
  const [draft, setDraft] = useState("");
  const example = useMainPresentation()?.example ?? null;

  const thread = useQuery({
    queryKey: forkId === undefined ? threadKey : forkThreadKey(forkId),
    queryFn: async () => {
      const { data, error } =
        forkId === undefined
          ? await api.GET("/api/project/conversations/integration")
          : await api.GET("/api/project/forks/{fork_id}/conversation", { params: { path: { fork_id: forkId } } });
      if (error || !data) throw new Error(failureMessage(error, "The conversation did not load."));
      return data;
    },
  });

  const send = useMutation({
    mutationFn: async (text: string) => {
      const { error } =
        forkId === undefined
          ? await api.POST("/api/project/conversations/integration/messages", { body: { text } })
          : await api.POST("/api/project/forks/{fork_id}/messages", { params: { path: { fork_id: forkId } }, body: { text } });
      if (error) throw new Error(failureMessage(error, "The studio did not accept the message."));
    },
    onSuccess: async () => {
      setDraft("");
      await queries.invalidateQueries({ queryKey: forkId === undefined ? threadKey : forkThreadKey(forkId) });
    },
  });

  const stop = useMutation({
    mutationFn: async (replyId: string) => {
      const { error } =
        forkId === undefined
          ? await api.POST("/api/project/conversations/integration/replies/{reply_id}/stop", {
              params: { path: { reply_id: replyId } },
            })
          : await api.POST("/api/project/forks/{fork_id}/replies/{reply_id}/stop", {
              params: { path: { fork_id: forkId, reply_id: replyId } },
            });
      if (error) throw new Error(failureMessage(error, "The studio did not stop the reply."));
    },
    onSuccess: () => queries.invalidateQueries({ queryKey: forkId === undefined ? threadKey : forkThreadKey(forkId) }),
  });

  const entries: Entry[] = thread.data?.entries ?? [];
  const replying = entries.some(inFlight);
  const streaming = entries.find((entry): entry is AgentEntry => entry.kind === "agent" && entry.state === "streaming");
  const [refusal, setRefusal] = useState(false);
  const refused = refusal && replying;

  const scroller = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  useLayoutEffect(() => {
    const view = scroller.current;
    if (view && pinned.current) view.scrollTop = view.scrollHeight;
  }, [thread.data]);

  const submit = () => {
    const text = draft.trim();
    if (!text) return;
    if (replying) {
      setRefusal(true);
      return;
    }
    setRefusal(false);
    send.mutate(text);
  };

  return (
    <>
      <Box
        ref={scroller}
        onScroll={(event) => {
          const view = event.currentTarget;
          pinned.current = view.scrollHeight - view.scrollTop - view.clientHeight < 24;
        }}
        sx={{ flex: 1, minHeight: 0, overflowY: "auto", p: 2, display: "flex", flexDirection: "column", gap: 1.5 }}
      >
        <Box sx={{ mt: "auto" }} />
        {thread.isError && <Alert severity="error">{thread.error.message}</Alert>}
        {thread.data && entries.length === 0 && example === null && <Typography sx={muted}>No messages yet</Typography>}
        {entries.map((entry) => {
          if (entry.kind === "operator") return <OperatorTurn key={entry.id} text={entry.text} />;
          if (entry.kind === "fork_divider") return <ForkDivider key="fork-divider" entry={entry} />;
          return <AgentTurn key={entry.id} entry={entry} onOpenVersion={onOpenVersion} forkId={forkId} />;
        })}
      </Box>
      <Box
        component="form"
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
        sx={{ flex: "none", p: 2, borderTop: "1px solid #23262C", display: "flex", flexDirection: "column", gap: 1 }}
      >
        {refused && <Alert severity="info">A reply is still in progress. Send your message when it finishes, or stop the reply.</Alert>}
        {send.isError && <Alert severity="error">{send.error.message}</Alert>}
        {stop.isError && <Alert severity="error">{stop.error.message}</Alert>}
        {example !== null && forkId === undefined && (
          <Box>
            <Button size="small" variant="text" onClick={() => setDraft(example.text)} sx={{ textTransform: "none", fontSize: 12.5, px: 0.5 }}>
              {example.label}
            </Button>
          </Box>
        )}
        <TextField
          size="small"
          label="Message"
          multiline
          maxRows={6}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              submit();
            }
          }}
        />
        <Box sx={{ display: "flex", justifyContent: "flex-end", gap: 1 }}>
          {streaming && (
            <Button variant="outlined" color="inherit" disabled={stop.isPending} onClick={() => stop.mutate(streaming.id)}>
              Stop reply
            </Button>
          )}
          <Button type="submit" variant="contained" disabled={send.isPending}>
            Send
          </Button>
        </Box>
      </Box>
    </>
  );
}

/** Where the fork's own conversation begins: the result it came from, and the studio's words for what the fork did with the position. */
function ForkDivider({ entry }: { entry: DividerEntry }) {
  return (
    <Box role="group" aria-label="Fork divider" sx={{ borderTop: "1px solid #3A3F47", pt: 1, display: "flex", flexDirection: "column", gap: 0.5 }}>
      <Link component={RouterLink} to={entry.origin.link} sx={{ fontSize: 12.5 }}>
        {`Forked from ${entry.origin.attempt_id}`}
      </Link>
      <Typography sx={muted}>{entry.prefix.words}</Typography>
    </Box>
  );
}

function OperatorTurn({ text }: { text: string }) {
  return (
    <Typography sx={{ fontSize: 13, alignSelf: "flex-end", maxWidth: "88%", p: "6px 10px", borderRadius: 2, bgcolor: "#22262D", whiteSpace: "pre-wrap" }}>
      {text}
    </Typography>
  );
}

/** What Trellis recorded about a draft, in its own words. Readiness comes from the proposal's versions, never from the agent's text. */
function DraftNote({ note, onOpenVersion, forkId }: { note: Note; onOpenVersion: (versionId: string) => void; forkId?: string }) {
  const versions = useVersionList(forkId);
  if (note.kind === "draft_refused")
    return (
      <Alert severity="warning" role="group" aria-label="Draft not saved" sx={{ fontSize: 12.5 }}>
        <Typography sx={{ fontSize: 12.5 }}>{note.message}</Typography>
      </Alert>
    );
  const short = shortId(note.version_id);
  const kind = versions.data?.find((version) => version.id === note.version_id)?.readiness.kind;
  if (!note.created)
    return (
      <Box role="group" aria-label={`Draft of version ${short}`}>
        <Typography sx={{ fontSize: 12.5 }}>{`No change. The draft matched version ${short}.`}</Typography>
      </Box>
    );
  return (
    <Box role="group" aria-label={`Draft of version ${short}`} sx={{ display: "flex", flexDirection: "column", alignItems: "flex-start", gap: 0.5 }}>
      <Typography sx={{ fontSize: 12.5 }}>{`Drafted version ${short}`}</Typography>
      {kind && <Typography sx={{ fontSize: 12.5 }}>{readinessWord[kind]}</Typography>}
      <Button size="small" variant="outlined" color="inherit" onClick={() => onOpenVersion(note.version_id)}>
        {`Open version ${short}`}
      </Button>
    </Box>
  );
}

function AgentTurn({ entry, onOpenVersion, forkId }: { entry: AgentEntry; onOpenVersion: (versionId: string) => void; forkId?: string }) {
  const label = stateWords[entry.state];
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.5, maxWidth: "92%" }}>
      {entry.text && <Typography sx={{ fontSize: 13, whiteSpace: "pre-wrap" }}>{entry.text}</Typography>}
      {entry.notes.map((note, index) => (
        <DraftNote key={index} note={note} onOpenVersion={onOpenVersion} forkId={forkId} />
      ))}
      {label && <Typography sx={muted}>{label}</Typography>}
      {entry.failure && (
        <Alert severity="warning" role="group" sx={{ fontSize: 12.5 }}>
          <Typography sx={{ fontSize: 12.5 }}>{entry.failure.what_failed}</Typography>
          <Typography sx={{ fontSize: 12.5 }}>{entry.failure.what_still_works}</Typography>
        </Alert>
      )}
    </Box>
  );
}
