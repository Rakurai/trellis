import { Alert, Box, Button, CircularProgress, Divider, TextField, Typography } from "@mui/material";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useState, type FormEvent } from "react";
import { sectionLabel } from "./browseStyles";
import { type ProjectDirectory, useAdoptStudio } from "./projects";
import { studioKey } from "./studio";
import { viewportHeight } from "./theme";

const projectsKey = ["projects"] as const;

function StartProject({ directory, suggestedTitle }: { directory: ProjectDirectory; suggestedTitle: string }) {
  const adopt = useAdoptStudio();
  const [title, setTitle] = useState(suggestedTitle);
  const start = useMutation({ mutationFn: (named: string) => directory.create(named), onSuccess: adopt });
  function submit(event: FormEvent) {
    event.preventDefault();
    start.mutate(title);
  }
  return (
    <Box component="form" onSubmit={submit} sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
      <Typography sx={sectionLabel}>Start a project</Typography>
      <Box sx={{ display: "flex", gap: 1.5, alignItems: "flex-start" }}>
        <TextField
          label="Project title"
          value={title}
          onChange={(event) => setTitle(event.target.value)}
          disabled={start.isPending}
          size="small"
          fullWidth
          slotProps={{ htmlInput: { spellCheck: false } }}
        />
        <Button
          type="submit"
          variant="contained"
          disabled={start.isPending}
          startIcon={start.isPending ? <CircularProgress size={14} color="inherit" /> : undefined}
          sx={{ flex: "none", height: 40 }}
        >
          Start project
        </Button>
      </Box>
      {start.isError && <Alert severity="error">{start.error.message}</Alert>}
    </Box>
  );
}

/** The chooser for a studio that offers named projects: pick one by name, or start a new one under an editable title. */
export function NamedProjectChooser({ directory }: { directory: ProjectDirectory }) {
  const queries = useQueryClient();
  const adopt = useAdoptStudio();
  const heading = useId();
  // Whatever the previously open project left in the cache is not this list's to show or to hand to the next project.
  useEffect(() => {
    queries.removeQueries({ predicate: ({ queryKey }) => queryKey[0] !== studioKey[0] && queryKey[0] !== projectsKey[0] });
  }, [queries]);

  const listing = useQuery({ queryKey: projectsKey, queryFn: () => directory.list(), gcTime: 0 });
  const open = useMutation({ mutationFn: (name: string) => directory.open(name), onSuccess: adopt });

  return (
    <Box sx={{ minHeight: viewportHeight, display: "grid", placeItems: "center", p: 3 }}>
      <Box
        sx={{
          width: 520,
          maxWidth: "100%",
          display: "flex",
          flexDirection: "column",
          gap: 2.5,
          p: 3,
          bgcolor: "background.paper",
          border: 1,
          borderColor: "divider",
          borderRadius: "10px",
        }}
      >
        <Typography id={heading} component="h1" sx={{ fontSize: 19, fontWeight: 650, letterSpacing: "-.01em" }}>
          Projects
        </Typography>
        {listing.isPending && <CircularProgress aria-label="Loading projects" size={24} />}
        {listing.isError && <Alert severity="error">{listing.error.message}</Alert>}
        {open.isError && <Alert severity="error">{open.error.message}</Alert>}
        {listing.data && (
          <>
            <Box component="ul" aria-label="Projects" sx={{ m: 0, p: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: 1 }}>
              {listing.data.projects.map(({ name, summary }, position) => (
                <Box component="li" key={name}>
                  <Button
                    aria-label={name}
                    aria-describedby={`${heading}-${position}`}
                    onClick={() => open.mutate(name)}
                    disabled={open.isPending}
                    color="inherit"
                    sx={{
                      width: "100%",
                      justifyContent: "flex-start",
                      textAlign: "left",
                      textTransform: "none",
                      p: "10px 14px",
                      border: 1,
                      borderColor: "divider",
                      borderRadius: "8px",
                      flexDirection: "column",
                      alignItems: "flex-start",
                    }}
                  >
                    <Typography aria-hidden sx={{ fontSize: 14.5, fontWeight: 650 }}>
                      {name}
                    </Typography>
                    <Typography id={`${heading}-${position}`} sx={{ fontSize: 12.5, color: "text.secondary" }}>
                      {summary}
                    </Typography>
                  </Button>
                </Box>
              ))}
            </Box>
            <Divider />
            <StartProject key={listing.data.suggestedTitle} directory={directory} suggestedTitle={listing.data.suggestedTitle} />
          </>
        )}
      </Box>
    </Box>
  );
}
