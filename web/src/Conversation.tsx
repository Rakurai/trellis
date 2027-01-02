import {
  AssistantRuntimeProvider,
  AttachmentPrimitive,
  MessagePrimitive,
  ComposerPrimitive,
  ThreadPrimitive,
  useAui,
  useExternalStoreRuntime,
  type ThreadMessageLike,
} from "@assistant-ui/react";
import { ProjectFiles } from "./ProjectFiles";
import AddIcon from "@mui/icons-material/Add";
import ArrowUpwardIcon from "@mui/icons-material/ArrowUpward";
import StopIcon from "@mui/icons-material/Stop";
import { Alert, Box, Button, Chip, IconButton, Stack, TextField, Typography } from "@mui/material";
import { useEffect, useState } from "react";
import { type Schema, type StudioProps, type Tab, upload, useFileUrl } from "./studio";

import { temporary, useMediaFacts, type MediaRef } from "./media";
import { sourceKey, sourceOf } from "./pictureData";
import { usePictures } from "./Pictures";
import { useUnsent, dispatched, swapped, refused } from "./unsent";
import { changeLabel, draftBasis } from "./TabSidebar";

type Entry = NonNullable<Tab["thread"]>["entries"][number];
type Reply = Schema["AgentEntry"];

function Sharing({ item }: { item: MediaRef }) {
  const path = item.source.kind === "upload" ? item.source.id : item.source.path;
  const { data: facts, refetch } = useMediaFacts(path, item.project);
  if (temporary(facts)) return <Button onClick={() => void refetch()}>Retry inspection</Button>;
  if (facts?.kind !== "video") return null;
  return <Typography component="span" variant="caption">
    {facts.issue ? facts.reason ?? "Frame inspection unavailable" : "Agent can inspect sampled frames"}
  </Typography>;
}

/** The runtime gets metadata only. The project file endpoint supplies content on demand. */
const toMessage = (entry: Entry): ThreadMessageLike => {
  if (entry.kind === "agent") return { id: entry.id, role: "assistant", content: entry.text };
  const uploads = entry.attachments.map((path, index) => ({ path, label: "Attachment " + (index + 1) }));
  return {
    id: entry.id,
    role: "user",
    content: entry.text,
    attachments: [...uploads, ...(entry.pictures ?? [])].map(({ path, label }) => ({
      id: path,
      type: "file",
      name: label,
      content: [],
      status: { type: "complete" },
    })),
  };
};

/** The composer's text follows the staged message, which survives switching and refusal. */
function Mirror({ text }: { text: string }) {
  const aui = useAui();
  useEffect(() => {
    if (aui.composer.getState().text !== text) aui.composer.setText(text);
  }, [aui, text]);
  return null;
}

export function Conversation(props: StudioProps & { tab: Tab }) {
  // A new runtime per project and branch keeps one thread, composer and pending send from reaching another.
  return <Scoped key={JSON.stringify([props.state.project?.path ?? "", props.tab.id])} {...props} />;
}

function useOutgoing(project: string, branch: string) {
  const message = useUnsent(project, branch);
  const { selected } = usePictures();
  const { excluded, pictures, change } = message;
  const included = pictures ?? selected.filter((picture) => !excluded.includes(sourceKey(picture)));
  // A selection removed from the drawer no longer needs an exclusion. Selecting it again includes it.
  useEffect(() => {
    if (excluded.some((path) => !selected.some((picture) => sourceKey(picture) === path)))
      change((now) => ({
        ...now,
        excluded: now.excluded.filter((path) => selected.some((picture) => sourceKey(picture) === path)),
      }));
  }, [excluded, selected, change]);
  return { ...message, included, selected, count: message.files.length + included.length };
}

export function AttachmentCount({ project, branch }: { project: string; branch: string }) {
  const { count } = useOutgoing(project, branch);
  return count ? (
    <Typography component="span" variant="caption" aria-label={`${count} message attachment${count === 1 ? "" : "s"}`}>
      {count}
    </Typography>
  ) : null;
}

function Scoped({ state, act, busy, tab }: StudioProps & { tab: Tab }) {
  const fileUrl = useFileUrl();
  const { text, files, pictures, failed, blocked, pending, uploading, change, included, selected, count } =
    useOutgoing(state.project?.path ?? "", tab.id);
  const locked = !!pending && !!failed;
  const ordinals = new Map(selected.map((picture, index) => [sourceKey(picture), index + 1]));
  const tip = state.changes?.find((item) => item.id === tab.tip);
  const basis = draftBasis(tab, tip);
  const parent = state.changes?.find((item) => item.id === basis);
  const last = tab.entries?.at(-1);
  const reserved = last && "search" in last && !last.adopted && !last.dismissed;
  const [error, setError] = useState("");
  const entries = tab.thread?.entries ?? [];
  const reply = entries.findLast(
    (entry): entry is Reply => entry.kind === "agent" && (entry.state === "streaming" || entry.state === "stopping"),
  );
  const attempt = async (work: () => Promise<void>) => {
    try {
      await work();
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "The request was refused.");
    }
  };
  const runtime = useExternalStoreRuntime({
    messages: entries,
    convertMessage: toMessage,
    isRunning: tab.replying,
    isDisabled: !state.agent,
    isSendDisabled: busy || uploading || !!pending || blocked || included.length > 4,
    // The staged content leaves the slot when sent. A refusal puts back only that content, or parks it beside anything newer.
    onNew: async () => {
      if (pending || blocked || uploading) return;
      const shared = included.map((picture) => ({ ...sourceOf(picture), label: picture.label }));
      const sent = change((now) => dispatched(now, shared));
      const args = {
        tab: tab.id,
        text: sent.text,
        attachments: sent.files.map((file) => file.id),
        pictures: shared.map(sourceOf),
        basis: basis ?? null,
      };
      try {
        await act("send", args);
        change((now) => ({ ...now, pending: undefined }));
        setError("");
      } catch (e) {
        change(refused);
        setError(e instanceof Error ? e.message : "The request was refused.");
      }
    },
    onCancel: () =>
      attempt(async () => {
        if (!reply) throw new Error("There is no reply to stop.");
        await act("stop_reply", { tab: tab.id, id: reply.id });
      }),
  });
  const byId = new Map(entries.map((entry) => [entry.id, entry]));
  const undo = tab.undo;
  const undoable = !!undo && tab.draft?.draft_id === undo.draft_id && tab.draft.revision === undo.revision;
  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <Mirror text={text} />
      <Stack spacing={1} sx={{ p: 1.5, flex: 1, minHeight: 320 }}>
        <Typography noWrap sx={{ flexShrink: 0, color: "text.secondary", typography: "caption" }}>
          <span>{basis ? `From ${parent ? changeLabel(parent) : basis}` : "No parent"}</span>
          {" · Send can edit a draft without approving it"}
        </Typography>
        {(reserved || tab.pending) && (
          <Typography variant="caption" color="text.secondary">
            Studio can inspect while work is pending.
          </Typography>
        )}
        <ThreadPrimitive.Root render={<Stack sx={{ flex: 1, minHeight: 96 }} />}>
          <ThreadPrimitive.Viewport
            render={
              <Stack spacing={2} tabIndex={0} aria-label="Conversation history" sx={{ flex: 1, overflow: "auto" }} />
            }
          >
            <ThreadPrimitive.Messages>
              {({ message }) => {
                const entry = byId.get(message.id);
                if (!entry) return null;
                const edit = undo?.reply_id === entry.id ? undo : null;
                const summary = entry.kind === "agent" && (entry.edit_summary || edit?.summary);
                return (
                  <Box
                    sx={{
                      p: 1,
                      borderRadius: 2,
                      ...(entry.kind === "operator" && {
                        bgcolor: "action.hover",
                        ml: 4,
                        px: 2,
                        py: 1.25,
                        borderBottomRightRadius: 0,
                      }),
                    }}
                  >
                    {entry.kind === "agent" && (
                      <Typography
                        component="div"
                        variant="body2"
                        sx={{ display: "flex", alignItems: "center", gap: 1, fontWeight: 700, mb: 1 }}
                      >
                        <img src="/trellis-mark.svg" alt="" width={16} /> Studio
                        {entry.state !== "completed" && ` · ${entry.state}`}
                      </Typography>
                    )}
                    <Typography
                      component="div"
                      variant="body2"
                      sx={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere", lineHeight: 1.6 }}
                    >
                      <MessagePrimitive.Parts />
                    </Typography>
                    {entry.kind === "operator" && (
                      <MessagePrimitive.Attachments>
                        {({ attachment }) => (
                          <AttachmentPrimitive.Root>
                            <Button
                              size="small"
                              href={fileUrl(attachment.id)}
                              title={attachment.id}
                              target="_blank"
                              rel="noreferrer"
                            >
                              <AttachmentPrimitive.Name />
                            </Button>
                          </AttachmentPrimitive.Root>
                        )}
                      </MessagePrimitive.Attachments>
                    )}
                    {entry.kind === "agent" && entry.frames?.map(frame => (
                      <Typography key={JSON.stringify([frame.source, frame.pts, frame.time_base])} variant="caption"
                        component="div" title={frame.source}>
                        Sampled {frame.path} · {frame.source.split("/").pop()} · {frame.time_seconds.toFixed(3)} s
                        {" "}(requested {frame.requested_seconds} s · PTS {frame.pts} × {frame.time_base})
                      </Typography>
                    ))}
                    {entry.kind === "agent" && entry.question && <Alert severity="info">{entry.question}</Alert>}
                    {entry.kind === "agent" && entry.failure && (
                      <Alert severity="warning">
                        {entry.failure.what_failed} {entry.failure.detail}
                      </Alert>
                    )}
                    {summary && (
                      <Alert
                        severity="info"
                        action={
                          edit &&
                          undoable && (
                            <Button
                              size="small"
                              disabled={busy}
                              onClick={() =>
                                attempt(() =>
                                  act("undo_edit", { tab: tab.id, draft_id: edit.draft_id, revision: edit.revision }),
                                )
                              }
                            >
                              Undo
                            </Button>
                          )
                        }
                      >
                        {summary}
                      </Alert>
                    )}
                  </Box>
                );
              }}
            </ThreadPrimitive.Messages>
          </ThreadPrimitive.Viewport>
        </ThreadPrimitive.Root>
        <Box
          component="section"
          tabIndex={0}
          aria-label="Message controls"
          sx={{ maxHeight: "58%", minHeight: 54, overflowY: "auto", py: 0.5 }}
        >
          <Stack spacing={1}>
            {!state.agent && (
              <Alert severity="info">
                Chat unavailable. You can still import a workflow, start a draft or edit directly.
                <details>
                  <summary>Chat setup</summary>
                  Configure the Studio model and ANTHROPIC_API_KEY to chat.
                </details>
              </Alert>
            )}
            {error && <Alert severity="error">{error}</Alert>}
            {(failed || blocked) && (
              <Alert severity="warning" sx={{ overflowWrap: "anywhere" }}>
                {blocked && "Check the thread before resending an unconfirmed message."}
                {failed && (
                  <Typography variant="body2">
                    Other message
                    {failed.text ? " “" + failed.text.slice(0, 80) + (failed.text.length > 80 ? "…" : "") + "”" : ""}
                  </Typography>
                )}
                {blocked && (
                  <Button size="small" onClick={() => change((now) => ({ ...now, blocked: false }))}>
                    Keep current
                  </Button>
                )}
                {failed && (
                  <Button size="small" disabled={!!pending || uploading} onClick={() => change(swapped)}>
                    {text || files.length || pictures ? "Swap with unsent message" : "Restore unsent message"}
                  </Button>
                )}
              </Alert>
            )}
            {tab.replying && <Typography variant="caption">Studio is replying and may revise this draft.</Typography>}
            <ComposerPrimitive.Root render={<Stack component="form" spacing={1} />}>
              {(files.length > 0 || included.length > 0) && (
                <Stack direction="row" spacing={0.5} useFlexGap sx={{ flexWrap: "wrap" }}>
                  <Typography variant="caption" sx={{ width: "100%" }}>
                    Next message · {count} {count === 1 ? "attachment" : "attachments"}{pictures && " · Restored"}
                  </Typography>
                  {files.map((file) => (
                    <Chip
                      key={file.id}
                      sx={{ height: "auto", minHeight: 32 }}
                      label={<Stack>{file.name}<Sharing item={{ project: state.project?.path ?? "", source: { kind: "upload", id: file.id } }} /></Stack>}
                      onDelete={
                        locked
                          ? undefined
                          : () => change((now) => ({ ...now, files: now.files.filter((f) => f.id !== file.id) }))
                      }
                    />
                  ))}
                  {included.map((picture) => (
                    <Chip
                      key={sourceKey(picture)}
                      title={picture.path}
                      sx={{ height: "auto", minHeight: 32 }}
                      label={
                        <Stack>
                          <span>
                            {ordinals.has(sourceKey(picture)) && <strong>{ordinals.get(sourceKey(picture))} · </strong>}
                            <span>{picture.label}</span>
                          </span>
                          <Sharing item={{ project: state.project?.path ?? "", source: sourceOf(picture) }} />
                        </Stack>
                      }
                      deleteIcon={
                        <span aria-label={"Remove " + picture.label + " from message"} title="Remove from this message">
                          ×
                        </span>
                      }
                      onDelete={
                        locked
                          ? undefined
                          : () =>
                              change((now) =>
                                now.pictures
                                  ? { ...now, pictures: now.pictures.filter((item) => sourceKey(item) !== sourceKey(picture)) }
                                  : { ...now, excluded: [...now.excluded, sourceKey(picture)] },
                              )
                      }
                    />
                  ))}
                </Stack>
              )}
              {included.length > 4 && <Alert severity="warning">Remove pictures to send up to four.</Alert>}
              {pictures && (
                <Button
                  size="small"
                  disabled={locked}
                  onClick={() => change((now) => ({ ...now, pictures: undefined, excluded: [] }))}
                >
                  Use current selection
                </Button>
              )}
              <Stack
                direction="row"
                sx={{
                  alignItems: "center",
                  gap: 0.5,
                  px: 0.75,
                  py: 0.5,
                  border: 1,
                  borderColor: "divider",
                  borderRadius: 2,
                  bgcolor: "background.paper",
                  "&:focus-within": { borderColor: "primary.main" },
                }}
              >
                <IconButton
                  component="label"
                  size="small"
                  aria-label={uploading ? "Attaching…" : "Attach"}
                  title={uploading ? "Attaching…" : "Attach a file"}
                  disabled={!state.agent || busy || locked || uploading}
                >
                  <AddIcon fontSize="small" />
                  <input
                    type="file"
                    hidden
                    disabled={locked || uploading}
                    onChange={async (e) => {
                      const file = e.target.files?.[0];
                      if (!file) return;
                      e.target.value = "";
                      change((now) => ({ ...now, uploading: true }));
                      try {
                        const uploaded = await upload(file, state.project?.path);
                        change((now) => ({
                          ...now,
                          uploading: false,
                          files: [...now.files, { id: uploaded.id, name: uploaded.name }],
                        }));
                      } catch (error) {
                        change((now) => ({ ...now, uploading: false }));
                        setError(error instanceof Error ? error.message : "The upload failed.");
                      }
                    }}
                  />
                </IconButton>
                <ProjectFiles
                  compact
                  forChat
                  project={state.project?.path}
                  disabled={!state.agent || busy || locked || !!uploading}
                  choose={(file) =>
                    change((now) => ({
                      ...now,
                      files: now.files.some((f) => f.id === file.id)
                        ? now.files
                        : [...now.files, { id: file.id, name: file.name }],
                    }))
                  }
                />
                <ComposerPrimitive.Input
                  disabled={locked}
                  autoFocus={false}
                  onChange={(event) => {
                    const next = event.target.value;
                    change((now) => ({ ...now, text: next }));
                  }}
                  render={
                    <TextField
                      variant="standard"
                      placeholder="Message Studio…"
                      multiline
                      maxRows={5}
                      fullWidth
                      slotProps={{ input: { disableUnderline: true }, htmlInput: { "aria-label": "Message Studio" } }}
                      sx={{ flex: 1, py: "5px" }}
                    />
                  }
                />
                {tab.replying ? (
                  <ComposerPrimitive.Cancel
                    render={<IconButton size="small" color="primary" aria-label="Stop" title="Stop" />}
                  >
                    <StopIcon fontSize="small" />
                  </ComposerPrimitive.Cancel>
                ) : (
                  <ComposerPrimitive.Send
                    render={<IconButton size="small" color="primary" aria-label="Send" title="Send" />}
                  >
                    <ArrowUpwardIcon fontSize="small" />
                  </ComposerPrimitive.Send>
                )}
              </Stack>
            </ComposerPrimitive.Root>
          </Stack>
        </Box>
      </Stack>
    </AssistantRuntimeProvider>
  );
}
