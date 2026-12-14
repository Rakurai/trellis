import { Alert, Box, Button, TextField, Typography } from "@mui/material";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContext, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useApi } from "./api/ApiContext";
import { EventsContext } from "./api/events";
import { failureMessage } from "./api/failureMessage";
import type { components } from "./api/schema";

type Entry = components["schemas"]["ThreadView"]["entries"][number];
type AgentEntry = components["schemas"]["AgentEntry"];

const threadKey = ["conversation", "integration"] as const;
const muted = { fontSize: 12, color: "#9097A1" } as const;
const stateWords: Partial<Record<AgentEntry["state"], string>> = {
  stopping: "Stopping",
  stopped: "Stopped",
  partial: "Incomplete",
};

const inFlight = (entry: Entry): entry is AgentEntry =>
  entry.kind === "agent" && (entry.state === "streaming" || entry.state === "stopping");

/**
 * The Integration thread as the studio stores it, with a composer. Streamed text arrives by refetching the stored
 * thread whenever the project event stream reports a new revision, so a dropped stream converges on reconnect.
 */
export function ConversationThread() {
  const api = useApi();
  const queries = useQueryClient();
  const openStream = useContext(EventsContext);
  const [draft, setDraft] = useState("");

  const thread = useQuery({
    queryKey: threadKey,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/project/conversations/integration");
      if (error || !data) throw new Error(failureMessage(error, "The conversation did not load."));
      return data;
    },
  });

  useEffect(() => {
    if (!openStream) return;
    const stream = openStream("/api/project/events");
    const refetch = () => void queries.invalidateQueries({ queryKey: threadKey });
    stream.addEventListener("ready", refetch);
    stream.addEventListener("thread", refetch);
    return () => stream.close();
  }, [openStream, queries]);

  const send = useMutation({
    mutationFn: async (text: string) => {
      const { error } = await api.POST("/api/project/conversations/integration/messages", { body: { text } });
      if (error) throw new Error(failureMessage(error, "The studio did not accept the message."));
    },
    onSuccess: async () => {
      setDraft("");
      await queries.invalidateQueries({ queryKey: threadKey });
    },
  });

  const stop = useMutation({
    mutationFn: async (replyId: string) => {
      const { error } = await api.POST("/api/project/conversations/integration/replies/{reply_id}/stop", {
        params: { path: { reply_id: replyId } },
      });
      if (error) throw new Error(failureMessage(error, "The studio did not stop the reply."));
    },
    onSuccess: () => queries.invalidateQueries({ queryKey: threadKey }),
  });

  const entries = thread.data?.entries ?? [];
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
        {thread.data && entries.length === 0 && <Typography sx={muted}>No messages yet</Typography>}
        {entries.map((entry) => (entry.kind === "operator" ? <OperatorTurn key={entry.id} text={entry.text} /> : <AgentTurn key={entry.id} entry={entry} />))}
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

function OperatorTurn({ text }: { text: string }) {
  return (
    <Typography sx={{ fontSize: 13, alignSelf: "flex-end", maxWidth: "88%", p: "6px 10px", borderRadius: 2, bgcolor: "#22262D", whiteSpace: "pre-wrap" }}>
      {text}
    </Typography>
  );
}

function AgentTurn({ entry }: { entry: AgentEntry }) {
  const label = stateWords[entry.state];
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.5, maxWidth: "92%" }}>
      {entry.text && <Typography sx={{ fontSize: 13, whiteSpace: "pre-wrap" }}>{entry.text}</Typography>}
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
