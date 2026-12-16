import { render, screen, within } from "@testing-library/react";
import { App } from "./App";
import { fakeStudio } from "./fakeStudio";

async function openWorkspace() {
  window.history.replaceState(null, "", "/integration");
  const studio = fakeStudio({ project: { name: "lighthouse", path: "/projects/lighthouse" } });
  render(<App api={studio.api} events={studio.events.open} />);
  return screen.findByRole("region", { name: "Trusted values" });
}

test("the form that registers a trusted value says the handle is public and what the guarantee does not cover", async () => {
  const region = await openWorkspace();

  expect(within(region).getByLabelText("Handle name")).toBeInTheDocument();
  expect(within(region).getByLabelText("Value")).toHaveAttribute("type", "password");
  expect(within(region).getByRole("button", { name: "Register value" })).toBeInTheDocument();
  expect(region).toHaveTextContent(/handle is public/i);
  expect(region).toHaveTextContent(/pasted .* before .* not protected/i);
  expect(region).toHaveTextContent(/common value .* block .* messages/i);
});
