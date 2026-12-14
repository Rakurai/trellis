import { useApi } from "./api/ApiContext";
import { failureMessage } from "./api/failureMessage";
import { ProjectPathForm } from "./ProjectPathForm";

/** Creates a project at a typed path. */
export function CreateProjectForm({ suggestedDirectory }: { suggestedDirectory: string }) {
  const api = useApi();
  return (
    <ProjectPathForm
      suggestedDirectory={suggestedDirectory}
      submitLabel="Create project"
      request={async (directory) => {
        const { data, error } = await api.POST("/api/projects", { body: { directory } });
        if (data) return data;
        throw new Error(failureMessage(error, "The studio could not create the project."));
      }}
    />
  );
}
