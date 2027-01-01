import { render } from "@testing-library/react";
import { useState, type ReactElement, type ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FileProject } from "./studio";

function Project({ children }: { children: ReactNode }) {
  const [client] = useState(() => new QueryClient());
  return <QueryClientProvider client={client}>
    <FileProject.Provider value="/example">{children}</FileProject.Provider>
  </QueryClientProvider>;
}

export function renderProject(ui: ReactElement) {
  return render(ui, { wrapper: Project });
}
