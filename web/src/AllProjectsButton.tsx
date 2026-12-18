import { Alert, Button, SvgIcon } from "@mui/material";
import { useMutation } from "@tanstack/react-query";
import { type ProjectDirectory, useAdoptStudio, useProjectDirectory } from "./projects";

function Return({ directory }: { directory: ProjectDirectory }) {
  const adopt = useAdoptStudio();
  const close = useMutation({ mutationFn: () => directory.close(), onSuccess: adopt });
  return (
    <>
      <Button
        onClick={() => close.mutate()}
        disabled={close.isPending}
        size="small"
        color="inherit"
        startIcon={
          <SvgIcon fontSize="small">
            <path d="M15.41 7.41 14 6l-6 6 6 6 1.41-1.41L10.83 12z" />
          </SvgIcon>
        }
        sx={{ m: "0 8px 4px", justifyContent: "flex-start", textTransform: "none", color: "#9097A1", fontSize: 12.5 }}
      >
        All projects
      </Button>
      {close.isError && (
        <Alert severity="error" sx={{ m: "0 8px" }}>
          {close.error.message}
        </Alert>
      )}
    </>
  );
}

/** The way back to the list of named projects; offered only where the studio has such a directory. */
export function AllProjectsButton() {
  const directory = useProjectDirectory();
  return directory ? <Return directory={directory} /> : null;
}
