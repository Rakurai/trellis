import { Alert, CircularProgress, Typography } from "@mui/material";
import { useQuery } from "@tanstack/react-query";
import { useApi } from "./api/ApiContext";

export function StudioSummary() {
  const api = useApi();
  const studio = useQuery({
    queryKey: ["studio"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/studio");
      if (error) throw new Error("The studio did not answer.");
      return data;
    },
  });

  if (studio.isPending) return <CircularProgress aria-label="Loading studio" />;
  if (studio.isError) return <Alert severity="error">{studio.error.message}</Alert>;
  return (
    <Typography>
      {studio.data.project ? `Project ${studio.data.project.name}` : "No project open"}
    </Typography>
  );
}
