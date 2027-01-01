import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import FolderOpen from "@mui/icons-material/FolderOpen";
import {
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
import { MediaPreview } from "./MediaView";

export function ProjectFiles({
  project,
  disabled,
  choose,
  compact,
  kind,
}: {
  compact?: boolean;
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
        <Picker key={project} project={project} close={() => setOpen(false)} choose={choose} kind={kind} />
      )}
    </>
  );
}

function Picker({ project, close, choose, kind }: { kind?: MediaKind; project: string; close: () => void; choose: (file: Upload) => void }) {
  const files = useQuery({
    queryKey: ["uploads", project],
    queryFn: ({ signal }) => projectUploads(project, signal),
    gcTime: 0,
  });
  const choices = files.data?.filter((item) => !kind || (item.media ? item.media.kind === kind : item.media_type.startsWith(`${kind}/`)));
  return (
    <Dialog open onClose={close} fullWidth maxWidth="xs">
      <DialogTitle>Project uploads</DialogTitle>
      <DialogContent>
        {files.isPending && "Loading…"}
        {files.isError && <Alert severity="error">{files.error.message}</Alert>}
        {choices?.length === 0 && <Typography>No uploads yet</Typography>}
        <List dense>
          {choices?.map((file) => (
            <ListItemButton
              key={file.id}
              disabled={!!kind && !!file.media?.issue}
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
                  file.media?.duration_seconds != null && file.media.duration_seconds.toFixed(2) + " s",
                  file.media?.has_audio && "Sound", file.media?.reason].filter(Boolean).join(" · ")}
              />
            </ListItemButton>
          ))}
        </List>
        <Button onClick={close}>Cancel</Button>
      </DialogContent>
    </Dialog>
  );
}
