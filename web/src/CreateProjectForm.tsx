import { Alert, Box, Button, CircularProgress, TextField, Typography } from "@mui/material";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useApi } from "./api/ApiContext";
import { studioKey, type StudioView } from "./studio";

/** Creates a project at a typed path; the server's refusal message is shown and the path stays editable. */
export function CreateProjectForm({ suggestedDirectory }: { suggestedDirectory: string }) {
  const api = useApi();
  const queries = useQueryClient();
  const [directory, setDirectory] = useState(suggestedDirectory);

  const create = useMutation({
    mutationFn: async (target: string) => {
      const { data, error } = await api.POST("/api/projects", { body: { directory: target } });
      if (data) return data;
      throw new Error(error?.error.message ?? "The studio could not create the project.");
    },
    onSuccess: (project) => {
      queries.setQueryData<StudioView>(studioKey, (studio) => ({
        suggested_directory: studio?.suggested_directory ?? suggestedDirectory,
        project,
      }));
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    create.mutate(directory);
  }

  return (
    <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center", p: 3 }}>
      <Box
        component="form"
        onSubmit={submit}
        sx={{
          width: 520,
          maxWidth: "100%",
          display: "flex",
          flexDirection: "column",
          gap: 2,
          p: 3,
          bgcolor: "background.paper",
          border: 1,
          borderColor: "divider",
          borderRadius: "10px",
        }}
      >
        <Typography component="h1" variant="h6">
          Create a project
        </Typography>
        <TextField
          label="Project directory"
          value={directory}
          onChange={(event) => setDirectory(event.target.value)}
          disabled={create.isPending}
          size="small"
          fullWidth
          slotProps={{ htmlInput: { spellCheck: false } }}
        />
        {create.isError && <Alert severity="error">{create.error.message}</Alert>}
        <Button
          type="submit"
          variant="contained"
          disabled={create.isPending}
          startIcon={create.isPending ? <CircularProgress size={14} color="inherit" /> : undefined}
          sx={{ alignSelf: "flex-start" }}
        >
          Create project
        </Button>
      </Box>
    </Box>
  );
}
