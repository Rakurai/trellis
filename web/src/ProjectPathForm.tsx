import { Alert, Box, Button, CircularProgress, TextField } from "@mui/material";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { studioKey, type ProjectView, type StudioView } from "./studio";

interface ProjectPathFormProps {
  suggestedDirectory: string;
  submitLabel: string;
  /** Asks the studio to act on the typed path; throws with the server's message when it refuses. */
  request: (directory: string) => Promise<ProjectView>;
}

/** A typed project path and a submit button; the studio's refusal is shown in words and the path stays editable. */
export function ProjectPathForm({ suggestedDirectory, submitLabel, request }: ProjectPathFormProps) {
  const queries = useQueryClient();
  const navigate = useNavigate();
  const [directory, setDirectory] = useState(suggestedDirectory);

  const submission = useMutation({
    mutationFn: request,
    onSuccess: (project) => {
      queries.setQueryData<StudioView>(studioKey, (studio) => ({
        suggested_directory: studio?.suggested_directory ?? suggestedDirectory,
        project,
        location: "integration",
        open_failure: null,
      }));
      void navigate("/integration", { replace: true });
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    submission.mutate(directory);
  }

  return (
    <Box component="form" onSubmit={submit} sx={{ display: "flex", flexDirection: "column", gap: 2 }}>
      <TextField
        label="Project directory"
        value={directory}
        onChange={(event) => setDirectory(event.target.value)}
        disabled={submission.isPending}
        size="small"
        fullWidth
        slotProps={{ htmlInput: { spellCheck: false } }}
      />
      {submission.isError && <Alert severity="error">{submission.error.message}</Alert>}
      <Button
        type="submit"
        variant="contained"
        disabled={submission.isPending}
        startIcon={submission.isPending ? <CircularProgress size={14} color="inherit" /> : undefined}
        sx={{ alignSelf: "flex-start" }}
      >
        {submitLabel}
      </Button>
    </Box>
  );
}
