import { useTransfers } from "./useTransfers";
import { checkAssignment } from "./media";
import { Button, Typography } from "@mui/material";
import { useLayoutEffect, useRef, useState } from "react";
import { importInput, upload } from "./studio";

/** Use the browser picker for an external path. Only recorded project files can be copied by the server. */
export function ImportInput({ replace, project, path, disabled, choose, onError, accept = "image/*,video/*" }: {
  /** The picker filter for an external file. */
  accept?: string;
  replace?: () => () => boolean;
  project?: string;
  path: string;
  disabled: boolean;
  choose: (path: string) => void;
  onError?: (reason: Error) => void;
}) {
  const transfers = useTransfers();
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
    const finish = (replace ?? transfers.replace)();
    setPending(true);
    setError("");
    let input;
    try {
      input = file ? await upload(file, project) : await importInput({ project, path });
      checkAssignment(input.media);
      if (input.media && !accept.includes(input.media.kind + "/*")) throw new Error("Wrong file type for this slot.");
    } catch (reason) {
      if (!finish() || !mounted.current) return;
      const failure = reason instanceof Error ? reason : new Error("Could not import the file.");
      if (onError) onError(failure);
      else setError(failure.message);
      return;
    } finally {
      if (mounted.current) setPending(false);
    }
    if (finish() && mounted.current) current.current(input.path);
  };
  return <>
    {path.startsWith("/") ? (
      <Button component="label" size="small" disabled={disabled || pending}>
        Choose file to import
        <input type="file" hidden accept={accept} disabled={disabled || pending} onChange={(event) => {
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
