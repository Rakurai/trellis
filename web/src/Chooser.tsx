import { Alert, Box, Button, CircularProgress, Tab, Tabs, TextField } from "@mui/material";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useApi } from "./api/ApiContext";
import { studioKey, type StudioView, unwrap } from "./queries";
import { viewportHeight } from "./theme";

type Choice = "create" | "open";

/** The first screen with no project open: create a project in a directory or open one. The studio's refusal shows on the form. */
export function Chooser({ suggestedDirectory, openFailure }: { suggestedDirectory: string; openFailure: StudioView["open_failure"] }) {
  const api = useApi();
  const queries = useQueryClient();
  const navigate = useNavigate();
  const [choice, setChoice] = useState<Choice>("create");
  const [directory, setDirectory] = useState(suggestedDirectory);

  const choose = useMutation({
    mutationFn: async () => {
      const body = { directory };
      return choice === "create"
        ? unwrap(await api.POST("/api/projects", { body }), "The studio could not create the project.")
        : unwrap(await api.POST("/api/projects/open", { body }), "The studio could not open the project.");
    },
    onSuccess: async () => {
      await queries.invalidateQueries({ queryKey: studioKey });
      void navigate("/", { replace: true });
    },
  });

  const submit = (event: FormEvent) => {
    event.preventDefault();
    choose.mutate();
  };

  return (
    <Box sx={{ minHeight: viewportHeight, display: "grid", placeItems: "center", p: 3 }}>
      <Box
        component="form"
        onSubmit={submit}
        sx={{ width: 520, maxWidth: "100%", display: "flex", flexDirection: "column", gap: 2, p: 3, bgcolor: "background.paper", border: 1, borderColor: "divider", borderRadius: "10px" }}
      >
        {openFailure && <Alert severity="error">{openFailure.message}</Alert>}
        <Tabs value={choice} onChange={(_event, value: Choice) => { setChoice(value); choose.reset(); }} aria-label="Project choice">
          <Tab value="create" label="Create a project" />
          <Tab value="open" label="Open a project" />
        </Tabs>
        <TextField
          label="Project directory"
          value={directory}
          onChange={(event) => setDirectory(event.target.value)}
          disabled={choose.isPending}
          size="small"
          fullWidth
          slotProps={{ htmlInput: { spellCheck: false } }}
        />
        {choose.isError && <Alert severity="error">{choose.error.message}</Alert>}
        <Button
          type="submit"
          variant="contained"
          disabled={choose.isPending}
          startIcon={choose.isPending ? <CircularProgress size={14} color="inherit" /> : undefined}
          sx={{ alignSelf: "flex-start" }}
        >
          {choice === "create" ? "Create project" : "Open project"}
        </Button>
      </Box>
    </Box>
  );
}
