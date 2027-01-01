import { assignmentProblem, mediaDetails, temporary, useMediaUrls } from "./media";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import FolderOpen from "@mui/icons-material/FolderOpen";
import {
  Box,
  IconButton,
  Alert,
  Button,
  Dialog,
  DialogTitle,
  DialogContent,
  List,
  ListItemButton,
  ListItemText,
  Typography,
} from "@mui/material";
import { projectUploads, type Upload } from "./studio";
import type { MediaKind } from "./EditFields";
import { MediaPreview, MediaView } from "./MediaView";

export function ProjectFiles({
  project,
  disabled,
  choose,
  compact,
  forChat = false,
  kind,
}: {
  compact?: boolean;
  forChat?: boolean;
  /** Offer only files of this media kind. */
  kind?: MediaKind;
  project?: string;
  disabled: boolean;
  choose: (file: Upload) => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      {compact ? (
        <IconButton
          aria-label="Project files"
          title="Attach a project file"
          disabled={disabled || !project}
          size="small"
          onClick={() => setOpen(true)}
        >
          <FolderOpen fontSize="small" />
        </IconButton>
      ) : (
        <Button size="small" disabled={disabled || !project} onClick={() => setOpen(true)}>
          Project files
        </Button>
      )}
      {open && !disabled && project && (
        <Picker forChat={forChat} key={project} project={project} close={() => setOpen(false)} choose={choose} kind={kind} />
      )}
    </>
  );
}

function Picker({ project, close, choose, kind, forChat }: { forChat: boolean; kind?: MediaKind; project: string; close: () => void; choose: (file: Upload) => void }) {
  const [active, setActive] = useState<string>();
  const urls = useMediaUrls();
  const files = useQuery({
    queryKey: ["uploads", project],
    queryFn: ({ signal }) => projectUploads(project, signal),
    gcTime: 0,
  });
  const choices = files.data?.filter((item) => !kind || (item.media ? item.media.kind === kind : item.media_type.startsWith(`${kind}/`)));
  const retry = files.data?.some(file => temporary(file.media ?? undefined));
  return (
    <Dialog open onClose={close} fullWidth maxWidth="xs">
      <DialogTitle>Project uploads</DialogTitle>
      <DialogContent>
        {files.isPending && "Loading…"}
        {files.isError && <Alert severity="error">{files.error.message}</Alert>}
        {retry && <Button disabled={files.isFetching} onClick={() => void files.refetch()}>Retry inspection</Button>}
        {!retry && choices?.length === 0 && <Typography>No uploads yet</Typography>}
        <List dense>
          {choices?.map((file) => (
            <Box component="li" key={file.id}>
              <ListItemButton
                disabled={!forChat && !!assignmentProblem(file.media)}
                onClick={() => {
                  choose(file);
                  close();
                }}
              >
                {(file.media_type.startsWith("image/") || file.media_type.startsWith("video/")) && (
                  <MediaPreview
                    path={file.id}
                    mediaType={file.media?.media_type ?? file.media_type}
                    label={file.name}
                    style={{ width: 48, height: 48, objectFit: "contain", marginRight: 12 }}
                  />
                )}
                <ListItemText
                  sx={{ overflowWrap: "anywhere" }}
                  primary={file.name}
                  secondary={[file.media?.media_type ?? file.media_type, file.size.toLocaleString() + " bytes",
                    mediaDetails(file.media), forChat ? file.media?.reason : assignmentProblem(file.media)].filter(Boolean).join(" · ")}
                />
              </ListItemButton>
              {file.media?.kind === "video" && <>
                <Button size="small" onClick={() => setActive(active === file.id ? undefined : file.id)}>
                  {active === file.id ? "Close preview" : "View movie"}
                </Button>
                <Button size="small" href={urls.download(file.id)} download>Save original</Button>
                {active === file.id && <MediaView active picture={{
                  label:file.name, path:file.id, media_type:file.media.media_type, facts:file.media,
                }}>{null}</MediaView>}
              </>}
            </Box>
          ))}
        </List>
        <Button onClick={close}>Cancel</Button>
      </DialogContent>
    </Dialog>
  );
}
