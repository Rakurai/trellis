import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";
import { ProjectPathForm } from "./ProjectPathForm";

/** Opens an existing project at a typed path. */
export function OpenProjectForm({ suggestedDirectory }: { suggestedDirectory: string }) {
  const api = useApi();
  return (
    <ProjectPathForm
      suggestedDirectory={suggestedDirectory}
      submitLabel="Open project"
      request={async (directory) => {
        const { data, error } = await api.POST("/api/projects/open", { body: { directory } });
        if (data) return data;
        throw new Error(failureMessage(error, "The studio could not open the project."));
      }}
    />
  );
}
