import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { card, cardsView, renderStudio, workspaceRoutes } from "./testSupport";

const older = card({ sha: "2".repeat(40), title: "Start from the lighthouse" });
const newer = card({ sha: "3".repeat(40), title: "Add film grain", metrics: { weighted_blend: 0.8123456, subject: 0.9 } });

test("cards read oldest to newest with their images first and their scores in words and numbers", async () => {
  renderStudio(workspaceRoutes({ "GET /api/project/branches/main/cards": () => cardsView({ cards: [older, newer] }) }));

  const articles = await screen.findAllByRole("article");
  expect(articles.map((article) => within(article).getByRole("heading", { level: 2 }).textContent)).toEqual(["Start from the lighthouse", "Add film grain"]);
  const grain = within(articles[1]!);
  expect(grain.getByRole("img", { name: "Add film grain, image 1" })).toHaveAttribute("src", "/api/project/cards/1/images/0");
  expect(grain.getByText("Weighted blend 0.812 · Subject 0.9")).toBeVisible();
});

test("a failed try shows its reason and an unavailable image says why", async () => {
  const failed = card({
    title: "Try a sharper sampler",
    outcome: "abandoned",
    abandoned: { reason: "render_failed", stage: "render", attempts: 2 },
    outputs: [],
    metrics: {},
  });
  const missing = card({
    sha: "4".repeat(40),
    title: "Add rain",
    outputs: [{ scores: null, checks: [], detections: null, missing_evidence: null, error: "Out of memory", image: { status: "unavailable", reason: "missing_file", message: "the file is gone" } }],
  });
  renderStudio(workspaceRoutes({ "GET /api/project/branches/main/cards": () => cardsView({ cards: [failed, missing] }) }));

  expect(await screen.findByText("Failed try: render failed (stage render, 2 attempts)")).toBeVisible();
  expect(screen.getByText("Image unavailable: the file is gone")).toBeVisible();
  expect(screen.getByText("Error: Out of memory")).toBeVisible();
});

test("the details load when opened, and older cards load before the oldest shown", async () => {
  const befores: (string | null)[] = [];
  const detailRequests: string[] = [];
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/cards": (request) => {
        const before = new URL(request.url).searchParams.get("before");
        befores.push(before);
        return before ? cardsView({ cards: [older] }) : cardsView({ cards: [newer], has_older: true });
      },
      [`GET /api/project/cards/${newer.sha}`]: (request) => (
        detailRequests.push(request.url),
        { ...newer, diff: "-seed 1\n+seed 2", diff_truncated: false, goal_yaml: "axes: [grain]" }
      ),
    }),
  );

  const grain = await screen.findByRole("article", { name: "Add film grain" });
  expect(detailRequests).toEqual([]);
  await userEvent.click(within(grain).getByRole("button", { name: /Details/ }));
  expect(await within(grain).findByText(/\+seed 2/)).toBeVisible();
  expect(within(grain).getByText("axes: [grain]")).toBeVisible();
  expect(within(grain).getByText("Grain makes the render feel photographic.")).toBeVisible();

  await userEvent.click(screen.getByRole("button", { name: "Show older" }));
  const articles = await screen.findAllByRole("article");
  expect(articles.map((article) => within(article).getByRole("heading", { level: 2 }).textContent)).toEqual(["Start from the lighthouse", "Add film grain"]);
  expect(befores).toEqual([null, newer.sha]);
  expect(screen.queryByRole("button", { name: "Show older" })).toBeNull();
});

test("a card without a goal says its images were not judged, not that a check failed", async () => {
  const unjudged = card({
    title: "Build the lighthouse",
    outcome: "unscored",
    eligible: false,
    metrics: {},
    outputs: [{ ...card({}).outputs[0]!, scores: null, missing_evidence: [{ kind: "analyst_not_configured", target: null }] }],
  });
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/cards": () => cardsView({ cards: [unjudged] }),
      [`GET /api/project/cards/${unjudged.sha}`]: () => ({ ...unjudged, diff: "", diff_truncated: false, goal_yaml: null }),
    }),
  );

  const article = within(await screen.findByRole("article", { name: "Build the lighthouse" }));
  expect(article.getByText("Not scored.")).toBeVisible();
  await userEvent.click(article.getByRole("button", { name: /Details/ }));
  expect(await article.findByText("This commit has no goal, so its images were not judged.")).toBeVisible();
  expect(article.queryByText(/analyst_not_configured/)).toBeNull();
});
