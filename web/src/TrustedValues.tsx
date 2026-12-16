import { Alert, Box, Button, TextField, Typography } from "@mui/material";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";

const trustedKey = ["trusted"] as const;

const UNRESOLVED_WORDS = "Unresolved: the credential store no longer holds its value";

/** The project's trusted handles and whether this machine can store a value. Only names and states cross the wire; never a value. */
function useTrusted() {
  const api = useApi();
  return useQuery({
    queryKey: trustedKey,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/project/trusted");
      if (error || !data) throw new Error(failureMessage(error, "The trusted values did not load."));
      return data;
    },
  });
}

/** Registers, replaces and deletes trusted values. A value is typed here, sent once and cleared; it is never listed, stored or cached. */
export function TrustedValues() {
  const api = useApi();
  const queries = useQueryClient();
  const trusted = useTrusted();
  const [handle, setHandle] = useState("");
  const [value, setValue] = useState("");
  const [sending, setSending] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const valueInput = useRef<HTMLInputElement>(null);
  // The value is sent from a plain request, not a mutation, so the mutation cache never holds it.
  const available = trusted.data?.store_available ?? true;

  async function register() {
    const name = handle.trim();
    const sent = value;
    setValue("");
    setSending(true);
    setFailure(null);
    setDone(null);
    try {
      const { data, error } = await api.PUT("/api/project/trusted/{handle}", {
        params: { path: { handle: name } },
        body: { value: sent },
      });
      if (error || !data) {
        setFailure(failureMessage(error, "The studio did not register the value."));
        return;
      }
      setDone(`${data.outcome === "replaced" ? "Replaced" : "Registered"} ${data.handle}.`);
      setHandle("");
      await queries.invalidateQueries({ queryKey: trustedKey });
    } finally {
      setSending(false);
    }
  }

  const remove = useMutation({
    mutationFn: async (name: string) => {
      const { data, error } = await api.DELETE("/api/project/trusted/{handle}", { params: { path: { handle: name } } });
      if (error || !data) throw new Error(failureMessage(error, "The studio did not delete the handle."));
      return data.handle;
    },
    onMutate: () => {
      setFailure(null);
      setDone(null);
    },
    onSuccess: async (name) => {
      setDone(`Deleted ${name}.`);
      await queries.invalidateQueries({ queryKey: trustedKey });
    },
    onError: (error) => setFailure(error.message),
  });

  return (
    <Box component="section" aria-labelledby="trusted-heading" sx={{ p: 3, display: "flex", flexDirection: "column", gap: 2 }}>
      <Typography id="trusted-heading" component="h2" sx={{ fontSize: 14, fontWeight: 600 }}>
        Trusted values
      </Typography>
      <Box sx={{ display: "flex", flexDirection: "column", gap: 0.5, color: "text.secondary", fontSize: 12.5 }}>
        <Typography sx={{ fontSize: "inherit" }}>
          The handle is public: the agent sees its name and can refer to it, never the value behind it.
        </Typography>
        <Typography sx={{ fontSize: "inherit" }}>
          A value pasted into the conversation before it was registered is not protected.
        </Typography>
        <Typography sx={{ fontSize: "inherit" }}>
          A common value such as a short word can block ordinary messages that contain it.
        </Typography>
        <Typography sx={{ fontSize: "inherit" }}>
          Replacing a value changes what the handle names from then on. Deleting a handle leaves it unresolved.
        </Typography>
      </Box>
      {!available && <Alert severity="warning">Registering a value is unavailable on this machine: it has no usable credential store.</Alert>}
      <Box
        component="form"
        onSubmit={(event) => {
          event.preventDefault();
          void register();
        }}
        sx={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 1.5 }}
      >
        <TextField size="small" label="Handle name" value={handle} onChange={(event) => setHandle(event.target.value)} disabled={!available} />
        <TextField
          size="small"
          label="Value"
          type="password"
          value={value}
          onChange={(event) => setValue(event.target.value)}
          disabled={!available}
          inputRef={valueInput}
          slotProps={{ htmlInput: { autoComplete: "off" } }}
        />
        <Button type="submit" variant="contained" disabled={!available || sending}>
          Register value
        </Button>
      </Box>
      {failure && <Alert severity="error">{failure}</Alert>}
      {done && <Alert severity="success">{done}</Alert>}
      {trusted.isError && <Alert severity="error">{trusted.error.message}</Alert>}
      <Box component="ul" aria-label="Registered handles" sx={{ listStyle: "none", m: 0, p: 0, display: "flex", flexDirection: "column", gap: 1 }}>
        {trusted.data?.handles.map((entry) => (
          <Box component="li" key={entry.handle} sx={{ display: "flex", alignItems: "center", gap: 1.5 }}>
            <Typography sx={{ fontSize: 13, fontWeight: 600 }}>{entry.handle}</Typography>
            <Typography sx={{ fontSize: 12.5, color: "text.secondary", flex: 1 }}>
              {entry.state === "resolved" ? "Registered" : UNRESOLVED_WORDS}
            </Typography>
            <Button
              size="small"
              disabled={!available}
              aria-label={`Replace ${entry.handle}`}
              onClick={() => {
                setHandle(entry.handle);
                setValue("");
                setFailure(null);
                setDone(null);
                valueInput.current?.focus();
              }}
            >
              Replace
            </Button>
            <Button size="small" color="error" aria-label={`Delete ${entry.handle}`} disabled={remove.isPending} onClick={() => remove.mutate(entry.handle)}>
              Delete
            </Button>
          </Box>
        ))}
      </Box>
    </Box>
  );
}
