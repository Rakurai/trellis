import { Alert, Box, Button, Divider, IconButton, TextField, Typography } from "@mui/material";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type DragEvent, Fragment, useRef, useState } from "react";
import { useApi } from "./api/ApiContext";
import { AttachmentThumb } from "./Attachment";
import { type AttachmentView, branchesKey, branchLabel, cardsKey, ensureOk, threadKey, unwrap, useBranches, useThread } from "./queries";
import { quiet } from "./theme";
import { useUnsent } from "./unsent";
import { usePinnedBottom } from "./usePinnedBottom";

type Entry = NonNullable<ReturnType<typeof useThread>["data"]>["entries"][number];
type AgentEntry = Extract<Entry, { kind: "agent" }>;

const stateWords: Partial<Record<AgentEntry["state"], string>> = { stopping: "Stopping", stopped: "Stopped", partial: "Incomplete" };

/**
 * One branch's conversation with a composer: text, with files from the picker or dropped on it. The stored thread is
 * the only copy; the workspace's event stream refetches it when it changes.
 */
export function Conversation({ branch }: { branch: string }) {
  const api = useApi();
  const queries = useQueryClient();
  const thread = useThread(branch);
  const [draft, setDraft] = useUnsent(branch);
  const [staged, setStaged] = useState<AttachmentView[]>([]);
  const picker = useRef<HTMLInputElement>(null);
  const { scroller, content, onScroll } = usePinnedBottom();
  const refetch = () => queries.invalidateQueries({ queryKey: threadKey(branch) });

  const send = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST("/api/project/branches/{branch}/thread/messages", {
          params: { path: { branch } },
          body: { text: draft.trim(), attachments: staged.map((file) => file.id) },
        }),
        "The studio did not accept the message.",
      ),
    onSuccess: async () => {
      setDraft("");
      setStaged([]);
      await refetch();
    },
  });
  const stop = useMutation({
    mutationFn: async (replyId: string) =>
      ensureOk(await api.POST("/api/project/branches/{branch}/thread/replies/{reply_id}/stop", { params: { path: { branch, reply_id: replyId } } }), "The studio did not stop the reply."),
    onSuccess: refetch,
  });
  const stopOperation = useMutation({
    mutationFn: async () => ensureOk(await api.POST("/api/project/branches/{branch}/card/stop", { params: { path: { branch } } }), "The studio did not stop the run."),
    onSettled: () => Promise.all([queries.invalidateQueries({ queryKey: cardsKey(branch) }), queries.invalidateQueries({ queryKey: branchesKey })]),
  });
  const attach = useMutation({
    mutationFn: async (file: File) =>
      unwrap(
        await api.POST("/api/project/branches/{branch}/attachments", {
          params: { path: { branch } },
          // The generated body types the file as a string; the form carries the real Blob.
          body: { file: file as unknown as string },
          bodySerializer: () => {
            const form = new FormData();
            form.append("file", file);
            return form;
          },
        }),
        `The studio did not accept ${file.name}.`,
      ),
    onSuccess: (uploaded) => setStaged((files) => [...files, uploaded]),
  });

  const branches = useBranches();
  const operating = branches.data?.run?.branch === branch;
  const entries = thread.data?.entries ?? [];
  const streaming = entries.find((entry): entry is AgentEntry => entry.kind === "agent" && entry.state === "streaming");
  const replying = entries.some((entry) => entry.kind === "agent" && (entry.state === "streaming" || entry.state === "stopping"));
  const canSend = draft.trim() !== "" && !replying && !operating && !send.isPending;
  const upload = (files: Iterable<File>) => [...files].forEach((file) => attach.mutate(file));
  const drop = (event: DragEvent) => {
    event.preventDefault();
    upload(event.dataTransfer.files);
  };

  return (
    <>
      <Box ref={scroller} onScroll={onScroll} sx={{ flex: 1, minHeight: 0, overflowY: "auto" }}>
        <Box ref={content} sx={{ p: 2, minHeight: "100%", display: "flex", flexDirection: "column", justifyContent: "flex-end", gap: 1.5 }}>
          {thread.isError && <Alert severity="error">{thread.error.message}</Alert>}
          {thread.data && entries.length === 0 && <Typography sx={quiet}>No messages yet</Typography>}
          {entries.map((entry, position) => (
            <Fragment key={entry.id}>
              {entry.kind === "operator" ? <OperatorTurn entry={entry} /> : <AgentTurn entry={entry} />}
              {thread.data?.parent && position === thread.data.shared - 1 && (
                <Divider sx={{ ...quiet, my: 0.5 }}>{`Shared with ${branchLabel(thread.data.parent)} up to here`}</Divider>
              )}
            </Fragment>
          ))}
        </Box>
      </Box>
      <Box
        component="form"
        onSubmit={(event) => {
          event.preventDefault();
          if (canSend) send.mutate();
        }}
        onDragOver={(event) => event.preventDefault()}
        onDrop={drop}
        sx={{ flex: "none", p: 2, borderTop: "1px solid #23262C", display: "flex", flexDirection: "column", gap: 1 }}
      >
        {send.isError && <Alert severity="error">{send.error.message}</Alert>}
        {branches.isError && <Alert severity="error">{branches.error.message}</Alert>}
        {stopOperation.isError && <Alert severity="error">{stopOperation.error.message}</Alert>}
        {stop.isError && <Alert severity="error">{stop.error.message}</Alert>}
        {attach.isError && <Alert severity="error">{attach.error.message}</Alert>}
        {staged.length > 0 && (
          <Box component="ul" aria-label="Attached files" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexWrap: "wrap", gap: 1 }}>
            {staged.map((file) => (
              <Box component="li" key={file.id} sx={{ display: "flex", alignItems: "flex-start" }}>
                <AttachmentThumb id={file.id} name={file.name} />
                <IconButton size="small" aria-label={`Remove ${file.name}`} onClick={() => setStaged(staged.filter((other) => other.id !== file.id))}>
                  ×
                </IconButton>
              </Box>
            ))}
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
              if (canSend) send.mutate();
            }
          }}
        />
        <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
          <input ref={picker} type="file" multiple hidden aria-label="Attach files" onChange={(event) => { upload(event.target.files ?? []); event.target.value = ""; }} />
          <Button variant="outlined" color="inherit" onClick={() => picker.current?.click()}>Attach</Button>
          {replying && !streaming && <Typography sx={quiet}>Reply in progress</Typography>}
          <Box sx={{ flex: 1 }} />
          {replying ? (
            <Button key="stop-reply" type="button" variant="outlined" color="inherit" disabled={!streaming || stop.isPending} onClick={() => streaming && stop.mutate(streaming.id)}>
              Stop
            </Button>
          ) : operating ? (
            <Button key="stop-operation" type="button" variant="outlined" color="inherit" disabled={stopOperation.isPending} onClick={() => stopOperation.mutate()}>
              Stop
            </Button>
          ) : (
            <Button key="send" type="submit" variant="contained" disabled={!canSend}>Send</Button>
          )}
        </Box>
      </Box>
    </>
  );
}

function OperatorTurn({ entry }: { entry: Extract<Entry, { kind: "operator" }> }) {
  return (
    <Box sx={{ alignSelf: "flex-end", maxWidth: "88%", p: "6px 10px", borderRadius: 2, bgcolor: "#22262D", display: "flex", flexDirection: "column", gap: 0.75 }}>
      {entry.attachments.length > 0 && (
        <Box sx={{ display: "flex", flexWrap: "wrap", gap: 0.75 }}>
          {entry.attachments.map((id) => <AttachmentThumb key={id} id={id} />)}
        </Box>
      )}
      {entry.text && <Typography sx={{ fontSize: 13, whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{entry.text}</Typography>}
    </Box>
  );
}

/** The agent's `**bold**` and `` `code` `` shown as such. Anything else it writes stays as typed. */
function marked(text: string) {
  return text.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`)/).map((part, position) => {
    if (part.length > 4 && part.startsWith("**") && part.endsWith("**")) return <strong key={position}>{part.slice(2, -2)}</strong>;
    if (part.length > 2 && part.startsWith("`") && part.endsWith("`")) return <code key={position}>{part.slice(1, -1)}</code>;
    return part;
  });
}

function AgentTurn({ entry }: { entry: AgentEntry }) {
  const label = stateWords[entry.state];
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 0.5, maxWidth: "92%" }}>
      {entry.text && <Typography sx={{ fontSize: 13, whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{marked(entry.text)}</Typography>}
      {label && <Typography sx={quiet}>{label}</Typography>}
      {entry.failure && (
        <Alert severity="warning" sx={{ fontSize: 12.5 }}>
          <Typography sx={{ fontSize: 12.5 }}>{entry.failure.what_failed}</Typography>
          <Typography sx={{ fontSize: 12.5 }}>{entry.failure.what_still_works}</Typography>
        </Alert>
      )}
    </Box>
  );
}
