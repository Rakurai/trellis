import { Alert, Box, Button, TextField, Typography } from "@mui/material";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";

const referencesKey = ["references"] as const;

/** The roles an operator can assign, in the order the form offers them; `unassigned` is never chosen. */
const assignableRoles = ["subject", "structure", "pose", "palette", "style", "texture", "other"] as const;
type AssignableRole = (typeof assignableRoles)[number];

/** The project's references, shared by the list and by anything that binds one. */
export function useReferences() {
  const api = useApi();
  return useQuery({
    queryKey: referencesKey,
    queryFn: async () => {
      const { data, error } = await api.GET("/api/project/references");
      if (error || !data) throw new Error(failureMessage(error, "The references did not load."));
      return data.references;
    },
  });
}

/** The project's reference images, each with the purpose the operator gave it, and a form to attach another. */
export function References() {
  const api = useApi();
  const queries = useQueryClient();
  const [purpose, setPurpose] = useState("");
  const [role, setRole] = useState<AssignableRole | "">("");
  const [file, setFile] = useState<File | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const references = useReferences();

  const attach = useMutation({
    mutationFn: async (upload: { file: File | null; purpose: string; role: AssignableRole | "" }) => {
      const { error } = await api.POST("/api/project/references", {
        // The generated body types the file as a string; the form carries the real Blob.
        body: { file: upload.file as unknown as string, purpose: upload.purpose, role: upload.role as AssignableRole },
        bodySerializer: () => {
          const form = new FormData();
          if (upload.file) form.append("file", upload.file);
          form.append("purpose", upload.purpose);
          form.append("role", upload.role);
          return form;
        },
      });
      if (error) throw new Error(failureMessage(error, "The studio did not accept the reference."));
    },
    onSuccess: async () => {
      setPurpose("");
      setRole("");
      setFile(null);
      if (fileInput.current) fileInput.current.value = "";
      await queries.invalidateQueries({ queryKey: referencesKey });
    },
  });

  return (
    <Box component="section" aria-labelledby="references-heading" sx={{ p: 3, display: "flex", flexDirection: "column", gap: 2 }}>
      <Typography id="references-heading" component="h2" sx={{ fontSize: 14, fontWeight: 600 }}>
        References
      </Typography>
      <Box
        component="form"
        // The studio explains a refusal in words; the browser's own validation bubble would pre-empt it.
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          attach.mutate({ file, purpose, role });
        }}
        sx={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 1.5 }}
      >
        <input
          ref={fileInput}
          type="file"
          accept="image/*"
          aria-label="Reference image"
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
        />
        <TextField
          size="small"
          label="Purpose"
          value={purpose}
          onChange={(event) => setPurpose(event.target.value)}
        />
        <TextField
          select
          required
          size="small"
          label="Role"
          value={role}
          onChange={(event) => setRole(event.target.value as AssignableRole | "")}
          slotProps={{ select: { native: true }, inputLabel: { shrink: true } }}
          sx={{ minWidth: 140 }}
        >
          <option value="" />
          {assignableRoles.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </TextField>
        <Button type="submit" variant="contained" disabled={attach.isPending}>
          Attach reference
        </Button>
      </Box>
      {attach.isError && <Alert severity="error">{attach.error.message}</Alert>}
      {references.isError && <Alert severity="error">{references.error.message}</Alert>}
      <Box component="ul" sx={{ listStyle: "none", m: 0, p: 0, display: "flex", flexWrap: "wrap", gap: 2 }}>
        {references.data?.map((reference) => (
          <Box component="li" key={reference.id} sx={{ width: 140, display: "flex", flexDirection: "column", gap: 0.5 }}>
            <Box
              component="img"
              src={`/api/project/references/${encodeURIComponent(reference.id)}/media`}
              alt={reference.filename}
              sx={{ width: "100%", height: 100, objectFit: "cover", borderRadius: 1, bgcolor: "#1C1F24" }}
            />
            <Typography sx={{ fontSize: 12.5 }}>{reference.purpose}</Typography>
            <Typography
              sx={{ fontSize: 11.5, color: reference.role === "unassigned" ? "warning.main" : "text.secondary" }}
            >
              Role: {reference.role}
            </Typography>
          </Box>
        ))}
      </Box>
    </Box>
  );
}
