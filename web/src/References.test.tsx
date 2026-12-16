import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "./App";
import { fakeStudio } from "./fakeStudio";

async function openWorkspace() {
  window.history.replaceState(null, "", "/integration");
  const studio = fakeStudio({ project: { name: "lighthouse", path: "/projects/lighthouse" } });
  render(<App api={studio.api} events={studio.events.open} />);
  const region = await screen.findByRole("region", { name: "References" });
  return { studio, region };
}

test("a reference the studio refuses is explained in words and is not listed", async () => {
  const { region } = await openWorkspace();
  const user = userEvent.setup();

  await user.upload(within(region).getByLabelText("Reference image"), new File(["png"], "pose.png", { type: "image/png" }));
  await user.click(within(region).getByRole("button", { name: "Attach reference" }));

  expect(await within(region).findByRole("alert")).toHaveTextContent("A reference needs an image and a purpose.");
  expect(within(region).queryByRole("listitem")).toBeNull();
});
