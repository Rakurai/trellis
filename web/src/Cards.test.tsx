import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { recordCard, recordDetail, recordsPage, renderStudio, workspaceRoutes } from "./testSupport";

const setup = recordCard({ kind: "project_setup", commit: "a".repeat(40), project_name: "lighthouse-images", platform: "example-image", request: undefined, summaries: undefined, counts: undefined, measurement_status: undefined });
const change = recordCard({ commit: "b".repeat(40), request: "Match the second-stage latent size to the first stage." });
const adoption = recordCard({ kind: "adoption", commit: "c".repeat(40), optimization_id: "opt-4", state: "applied", request: undefined, summaries: undefined, measurement_status: undefined });

test("a branch shows the setup, change and exploration cards that clo history returned, in its order", async () => {
  renderStudio(workspaceRoutes({ "GET /api/project/branches/main/records": () => recordsPage([setup, change, adoption]) }));

  const articles = await screen.findAllByRole("article");
  expect(articles.map((article) => article.getAttribute("aria-label"))).toEqual([
    "Project setup lighthouse-images",
    "Match the second-stage latent size to the first stage.",
    "Exploration opt-4",
  ]);
  expect(within(articles[2]!).getByText("applied")).toBeVisible();
});

test("older cards load by next_before, above the cards already shown, and are never shown twice", async () => {
  const befores: (string | null)[] = [];
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/records": (request) => {
        const before = new URL(request.url).searchParams.get("before");
        befores.push(before);
        return before ? recordsPage([setup]) : recordsPage([change, adoption], change.commit);
      },
    }),
  );

  await screen.findByRole("article", { name: "Exploration opt-4" });
  await userEvent.click(screen.getByRole("button", { name: "Show older" }));

  const articles = await screen.findAllByRole("article");
  expect(articles.map((article) => article.getAttribute("aria-label"))).toEqual([
    "Project setup lighthouse-images",
    "Match the second-stage latent size to the first stage.",
    "Exploration opt-4",
  ]);
  expect(befores).toEqual([null, change.commit]);
  expect(screen.queryByRole("button", { name: "Show older" })).toBeNull();
});

test("opening a card reads its record: request, intervention, each answer as recorded, summaries with coverage and the lesson", async () => {
  const output = (id: string) => ({ output_id: id, sample_id: `s-${id}`, media_type: "image/png", image: { status: "available", media_type: "image/png", url: `/api/project/records/${change.commit}/outputs/${id}/image` } });
  const answer = (output_id: string, fields: Record<string, unknown>) => ({ subject: { execution_id: "exec-7", sample_id: `s-${output_id}`, output_id }, question_id: "q-lighthouse", source: "vlm", availability: "available", ...fields });
  const detailRequests: string[] = [];
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/records": () => recordsPage([change]),
      [`GET /api/project/records/${change.commit}`]: (request) => (
        detailRequests.push(request.url),
        recordDetail({
          commit: change.commit,
          request: { instruction: "Match the second-stage latent size to the first stage.", context: "The reference shows the composition." },
          hypothesis: "Mismatched sizes cause the failure.",
          outputs: [output("output-1"), output("output-2"), output("output-3")],
          observations: [
            answer("output-1", { value: false }),
            answer("output-2", { availability: "unavailable", reason: "The analyst endpoint returned no answer." }),
            answer("output-3", { question_id: "q-caption", value: "" }),
            { subject: { execution_id: "exec-7" }, question_id: "q-warnings", source: "run", availability: "available", value: 0 },
          ],
          summaries: [{ summary_id: "s-lighthouse-fraction", value: 0, total: 3, available: 2, missing: 1 }],
          rubric: {
            questions: [
              { question_id: "q-lighthouse", text: "Is a lighthouse visible?", answer_type: "boolean" },
              { question_id: "q-caption", text: "What does the image show?", answer_type: "text" },
              { question_id: "q-warnings", text: "How many warnings were logged?", answer_type: "integer" },
            ],
            summaries: [],
          },
          lesson: "Matching 1024x1024 in both stages resolved it.",
        })
      ),
    }),
  );

  const article = within(await screen.findByRole("article", { name: /Match the second-stage/ }));
  expect(detailRequests).toEqual([]);
  await userEvent.click(article.getByRole("button", { name: /Details/ }));

  expect(await article.findByText("The reference shows the composition.")).toBeVisible();
  expect(article.getByText("Mismatched sizes cause the failure.")).toBeVisible();
  expect(article.getByText("Add a grain node after the decoder.")).toBeVisible();
  expect(article.getByText("Is a lighthouse visible? · output-1: No")).toBeVisible();
  expect(article.getByText("Is a lighthouse visible? · output-2: Unavailable (The analyst endpoint returned no answer.)")).toBeVisible();
  expect(article.getByText("What does the image show? · output-3: Empty answer")).toBeVisible();
  expect(article.getByText("How many warnings were logged?: 0")).toBeVisible();
  expect(article.getByText("s-lighthouse-fraction: 0 (2 of 3 available, 1 missing)")).toBeVisible();
  expect(article.getByText("Matching 1024x1024 in both stages resolved it.")).toBeVisible();
  expect(article.getByText(/\+seed 2/)).toBeVisible();
});

test("a card without a hypothesis shows none, an unscored card shows Optimus's recorded reason beside Not scored without opening Details, and no number", async () => {
  const unscored = recordCard({ commit: "d".repeat(40), request: "Try a sharper sampler", measurement_status: "unscored", summaries: [] });
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/records": () => recordsPage([unscored]),
      [`GET /api/project/records/${unscored.commit}`]: () =>
        recordDetail({ commit: unscored.commit, measurement_status: "unscored", lesson: null, lesson_absent_reason: "No requested measurement succeeded." }),
    }),
  );

  const article = within(await screen.findByRole("article", { name: "Try a sharper sampler" }));
  expect(await article.findByText("Not scored: No requested measurement succeeded.")).toBeVisible();
  expect(article.queryByText(/Hypothesis/)).toBeNull();
  expect(article.queryByText(/^0(\.0+)?$/)).toBeNull();
  await userEvent.click(article.getByRole("button", { name: /Details/ }));
  expect(await article.findByText("No lesson: No requested measurement succeeded.")).toBeVisible();
});

test("an unscored card whose record gives no reason says only that it is not scored, and invents none", async () => {
  const unscored = recordCard({ commit: "d".repeat(40), request: "Try a sharper sampler", measurement_status: "unscored", summaries: [] });
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/records": () => recordsPage([unscored]),
      [`GET /api/project/records/${unscored.commit}`]: () => recordDetail({ commit: unscored.commit, measurement_status: "unscored", lesson: null, lesson_absent_reason: null }),
    }),
  );

  const article = within(await screen.findByRole("article", { name: "Try a sharper sampler" }));
  expect(await article.findByText("Not scored.")).toBeVisible();
  expect(article.queryByText(/Not scored:/)).toBeNull();
});

test("an unscored card whose record cannot be read says so, and does not pass for a card with no reason", async () => {
  const unscored = recordCard({ commit: "d".repeat(40), request: "Try a sharper sampler", measurement_status: "unscored", summaries: [] });
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/records": () => recordsPage([unscored]),
      [`GET /api/project/records/${unscored.commit}`]: () => new Response(JSON.stringify({ error: { kind: "unreadable", message: "unreadable" } }), { status: 500 }),
    }),
  );

  const article = within(await screen.findByRole("article", { name: "Try a sharper sampler" }));
  expect(await article.findByText("Not scored. The reason could not be read.")).toBeVisible();
});

test("a card with an empty rubric shows its outputs and lesson and nothing resembling a score, rank or verdict", async () => {
  const unrated = recordCard({ commit: "2".repeat(40), request: "Unrated change", measurement_status: "no_rubric", summaries: [] });
  const output = { output_id: "output-1", sample_id: "s-output-1", media_type: "image/png", image: { status: "available", media_type: "image/png", url: `/api/project/records/${unrated.commit}/outputs/output-1/image` } };
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/records": () => recordsPage([unrated]),
      [`GET /api/project/records/${unrated.commit}`]: () =>
        recordDetail({ commit: unrated.commit, measurement_status: "no_rubric", outputs: [output], observations: [], summaries: [], rubric: { questions: [], summaries: [] }, lesson: "The grain survives the upscale." }),
    }),
  );

  const article = within(await screen.findByRole("article", { name: "Unrated change" }));
  await userEvent.click(article.getByRole("button", { name: /Details/ }));
  expect(await article.findByRole("img", { name: "Output output-1" })).toBeVisible();
  expect(article.getByText("The grain survives the upscale.")).toBeVisible();
  expect(article.queryByText(/score|rank|verdict|best|winner/i)).toBeNull();
  expect(article.queryByText(/^0(\.0+)?$/)).toBeNull();
  expect(article.queryByText(/Summaries/)).toBeNull();
});

test("a card that could not be read says so, a refused record shows Optimus's words, and the other cards still show", async () => {
  const unreadable = { status: "unreadable", commit: "e".repeat(40), message: "time: Field required" };
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/records": () => recordsPage([change, unreadable]),
      [`GET /api/project/records/${change.commit}`]: () => new Response(JSON.stringify({ error: { kind: "record_refused", message: `${change.commit} is not a commit Optimus wrote.` } }), { status: 404 }),
    }),
  );

  const broken = await screen.findByRole("article", { name: "Unreadable card eeeeeee" });
  expect(within(broken).getByText("time: Field required")).toBeVisible();
  const article = within(screen.getByRole("article", { name: /Match the second-stage/ }));
  await userEvent.click(article.getByRole("button", { name: /Details/ }));
  expect(await article.findByText(`${change.commit} is not a commit Optimus wrote.`)).toBeVisible();
});

test("every exploration card kind is titled as an exploration with its recorded state, never as a change", async () => {
  const exploration = (kind: string, id: string, state: string, fill: string) =>
    recordCard({ kind, commit: fill.repeat(40), optimization_id: id, state, request: undefined, summaries: undefined, measurement_status: undefined, counts: undefined });
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/records": () =>
        recordsPage([exploration("optimization_start", "opt-1", "unfinished", "1"), exploration("optimization_end", "opt-2", "finished", "2"), exploration("adoption", "opt-3", "applied", "3")]),
    }),
  );

  const articles = await screen.findAllByRole("article");
  expect(articles.map((article) => article.getAttribute("aria-label"))).toEqual(["Exploration opt-1", "Exploration opt-2", "Exploration opt-3"]);
  expect(within(articles[0]!).getByText("unfinished")).toBeVisible();
  expect(within(articles[1]!).getByText("finished")).toBeVisible();
  expect(within(articles[2]!).getByText("applied")).toBeVisible();
});

test("a change card shows its recorded measurement status and counts as written, with no verdict", async () => {
  const measured = recordCard({ commit: "1".repeat(40), request: "Measured change", measurement_status: "measured", counts: { completed: 2, abandoned: 1 } });
  const noRubric = recordCard({ commit: "2".repeat(40), request: "Unrated change", measurement_status: "no_rubric", counts: { completed: 1, abandoned: 0 } });
  renderStudio(workspaceRoutes({ "GET /api/project/branches/main/records": () => recordsPage([measured, noRubric]) }));

  const first = within(await screen.findByRole("article", { name: "Measured change" }));
  expect(first.getByText("Measurement: measured")).toBeVisible();
  expect(first.getByText("completed 2 · abandoned 1")).toBeVisible();
  const second = within(screen.getByRole("article", { name: "Unrated change" }));
  expect(second.getByText("Measurement: no_rubric")).toBeVisible();
  expect(second.getByText("completed 1 · abandoned 0")).toBeVisible();
  expect(screen.queryByText(/best|score|rank/i)).toBeNull();
});

test("opening a card shows every output with its observations, one without any, and a summary with no value as unavailable", async () => {
  const withOutputs = recordCard({ commit: "4".repeat(40), request: "Two outputs" });
  const answer = { subject: { execution_id: "exec-7", output_id: "output-1" }, question_id: "q-a", source: "vlm", availability: "available", value: true };
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/records": () => recordsPage([withOutputs]),
      [`GET /api/project/records/${withOutputs.commit}`]: () =>
        recordDetail({
          commit: withOutputs.commit,
          outputs: [{ output_id: "output-1", image: { status: "unavailable", outcome: "missing" } }, { output_id: "output-2", image: { status: "unavailable", outcome: "missing" } }],
          observations: [answer],
          summaries: [{ summary_id: "s-none", value: null, total: 2, available: 0, missing: 2 }],
          rubric: { questions: [{ question_id: "q-a", text: "Is it sharp?" }], summaries: [] },
        }),
    }),
  );

  const article = within(await screen.findByRole("article", { name: "Two outputs" }));
  await userEvent.click(article.getByRole("button", { name: /Details/ }));

  const first = within(await article.findByRole("region", { name: "Output output-1" }));
  expect(first.getByText("Is it sharp? · output-1: Yes")).toBeVisible();
  expect(within(article.getByRole("region", { name: "Output output-2" })).getByText("No observations.")).toBeVisible();
  expect(article.getByText("s-none: no value (0 of 2 available, 2 missing)")).toBeVisible();
});
