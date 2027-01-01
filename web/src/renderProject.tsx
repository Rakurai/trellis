import { render } from "@testing-library/react";
import type { ReactElement, ReactNode } from "react";
import { FileProject } from "./studio";

const Project = ({children}: {children: ReactNode}) => <FileProject.Provider value="/example">{children}</FileProject.Provider>;

export function renderProject(ui: ReactElement) {
  return render(ui, { wrapper: Project });
}
