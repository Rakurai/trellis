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
import { useFileUrl, projectUploads, type Upload } from "./studio";

export function ProjectFiles({
  project,
  disabled,
  choose,
  compact,
  imagesOnly = false,
}: {
  compact?: boolean;
  imagesOnly?: boolean;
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
        <Picker key={project} project={project} close={() => setOpen(false)} choose={choose} imagesOnly={imagesOnly} />
      )}
    </>
  );
}

function Picker({ project, close, choose, imagesOnly }: { imagesOnly: boolean; project: string; close: () => void; choose: (file: Upload) => void }) {
  const fileUrl = useFileUrl();
  const files = useQuery({
    queryKey: ["uploads", project],
    queryFn: ({ signal }) => projectUploads(project, signal),
    gcTime: 0,
  });
  const choices = files.data?.filter((item) => !imagesOnly || item.media_type.startsWith("image/"));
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
              onClick={() => {
                choose(file);
                close();
              }}
            >
              {file.media_type.startsWith("image/") && (
                <img
                  loading="lazy"
                  width="48"
                  height="48"
                  style={{ objectFit: "contain", marginRight: 12 }}
                  alt=""
                  src={fileUrl(file.id)}
                />
              )}
              <ListItemText
                sx={{ overflowWrap: "anywhere" }}
                primary={file.name}
                secondary={`${file.media_type} · ${file.size.toLocaleString()} bytes`}
              />
            </ListItemButton>
          ))}
        </List>
        <Button onClick={close}>Cancel</Button>
      </DialogContent>
    </Dialog>
  );
}
