import { Button, Typography } from "@mui/material";
import { useLayoutEffect, useRef, useState } from "react";
import { importInput, upload } from "./studio";

/** Use the browser picker for an external path. Only recorded project files can be copied by the server. */
export function ImportInput({ project, path, disabled, choose }: {
  project?: string;
  path: string;
  disabled: boolean;
  choose: (path: string) => void;
}) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const current = useRef(choose);
  const mounted = useRef(false);
  useLayoutEffect(() => {
    current.current = choose;
    mounted.current = true;
    return () => { mounted.current = false; };
  }, [choose]);
  if (!project || !path || path.startsWith("comfy/input/") || path.startsWith("comfy/output/")) return null;
  const copy = async (file?: File) => {
    setPending(true);
    setError("");
    try {
      const input = file ? await upload(file, project) : await importInput({ project, path });
      if (mounted.current) current.current(input.path);
    } catch (reason) {
      if (mounted.current) setError(reason instanceof Error ? reason.message : "Could not import the file.");
    } finally {
      if (mounted.current) setPending(false);
    }
  };
  return <>
    {path.startsWith("/") ? (
      <Button component="label" size="small" disabled={disabled || pending}>
        Choose file to import
        <input type="file" hidden accept="image/*" disabled={disabled || pending} onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file) void copy(file);
        }} />
      </Button>
    ) : (
      <Button size="small" disabled={disabled || pending} onClick={() => void copy()}>Import into inputs</Button>
    )}
    {error && <Typography variant="caption" color="error">{error}</Typography>}
  </>;
}
