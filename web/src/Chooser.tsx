import { Alert, Box, Button, CircularProgress, Tab, Tabs, TextField } from "@mui/material";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useApi } from "./api/ApiContext";
import { FailureAlert } from "./FailureBlock";
import { studioKey, StudioError, type StudioView, unwrap, usePlugins } from "./queries";
import { viewportHeight } from "./theme";

type Choice = "create" | "open";

/** The last segment of a directory path: the name a new project starts with. */
const lastSegment = (directory: string) => directory.split("/").filter(Boolean).at(-1) ?? "";

/** The first screen with no project open: create a project in a directory or open one. Optimus's refusal shows on the form in its own words. */
export function Chooser({ suggestedDirectory, openFailure }: { suggestedDirectory: string; openFailure: StudioView["open_failure"] }) {
  const api = useApi();
  const queries = useQueryClient();
  const navigate = useNavigate();
  const [choice, setChoice] = useState<Choice>("create");
  const [directory, setDirectory] = useState(suggestedDirectory);
  const [typedName, setTypedName] = useState<string | null>(null);
  const [chosenPlugin, setChosenPlugin] = useState<string | null>(null);
  const [artifact, setArtifact] = useState("");
  const plugins = usePlugins(choice === "create");

  const name = typedName ?? lastSegment(directory);
  const plugin = chosenPlugin ?? plugins.data?.default ?? "";

  const choose = useMutation({
    mutationFn: async () => {
      if (choice === "open") return unwrap(await api.POST("/api/projects/open", { body: { directory } }), "The studio could not open the project.");
      const body = { directory, name, plugin, initial_artifact: artifact.trim() === "" ? null : artifact.trim() };
      return unwrap(await api.POST("/api/projects", { body }), "The studio could not create the project.");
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

  const notAProject = choose.error instanceof StudioError && choose.error.optimus?.code === "NOT_A_PROJECT";
  const canCreate = choice === "open" || (plugins.isSuccess && name.trim() !== "" && plugin !== "");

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
        {choice === "create" && (
          <>
            <TextField label="Project name" value={name} onChange={(event) => setTypedName(event.target.value)} disabled={choose.isPending} size="small" fullWidth />
            {plugins.isError && <FailureAlert error={plugins.error} />}
            {plugins.isSuccess && (
              <TextField
                select
                label="Plugin"
                value={plugin}
                onChange={(event) => setChosenPlugin(event.target.value)}
                disabled={choose.isPending}
                size="small"
                fullWidth
                slotProps={{ select: { native: true } }}
              >
                {plugins.data.plugins.map((listed) => (
                  <option key={listed} value={listed}>
                    {listed}
                  </option>
                ))}
              </TextField>
            )}
            <TextField
              label="Starting artifact (optional)"
              value={artifact}
              onChange={(event) => setArtifact(event.target.value)}
              disabled={choose.isPending}
              size="small"
              fullWidth
              slotProps={{ htmlInput: { spellCheck: false } }}
            />
          </>
        )}
        {choose.isError && <FailureAlert error={choose.error} />}
        {notAProject && (
          <Button variant="outlined" onClick={() => { setChoice("create"); choose.reset(); }} sx={{ alignSelf: "flex-start" }}>
            Create a project in this folder
          </Button>
        )}
        <Button
          type="submit"
          variant="contained"
          disabled={choose.isPending || !canCreate}
          startIcon={choose.isPending ? <CircularProgress size={14} color="inherit" /> : undefined}
          sx={{ alignSelf: "flex-start" }}
        >
          {choice === "create" ? "Create project" : "Open project"}
        </Button>
      </Box>
    </Box>
  );
}
