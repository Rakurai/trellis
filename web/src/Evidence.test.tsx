import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { explorationDetail, optimusFailure, optimusRefusal, recordCard, recordDetail, recordsPage, renderStudio, workspaceRoutes } from "./testSupport";

const change = recordCard({ commit: "b".repeat(40), request: "Match the second-stage latent size to the first stage." });
const RECORD = `GET /api/project/records/${change.commit}`;

const available = (id: string, commit = change.commit) => ({ status: "available", media_type: "image/png", url: `/api/project/records/${commit}/outputs/${id}/image` });
const output = (id: string, image: Record<string, unknown>) => ({ output_id: id, sample_id: `s-${id}`, media_type: "image/png", image });
const answer = (output_id: string, fields: Record<string, unknown>) => ({
  subject: { execution_id: "exec-7", sample_id: `s-${output_id}`, output_id },
  question_id: "q-lighthouse",
  source: "vlm",
  availability: "available",
  ...fields,
});
const rubric = { questions: [{ question_id: "q-lighthouse", text: "Is a lighthouse visible?", answer_type: "boolean" }, { question_id: "q-warnings", text: "How many warnings were logged?" }], summaries: [] };

async function openDetails(name: string | RegExp) {
  const article = within(await screen.findByRole("article", { name }));
  await userEvent.click(article.getByRole("button", { name: /Details/ }));
  return article;
}

test("each output shows the image Optimus named or its state as Optimus reported it, and the card keeps the rest, every state apart", async () => {
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/records": () => recordsPage([change]),
      [RECORD]: () =>
        recordDetail({
          commit: change.commit,
          intervention: "Set the second-stage latent size to 1024x1024.",
          outputs: [
            output("output-1", available("output-1")),
            output("output-2", { status: "unavailable", outcome: "mismatched", media_type: "image/png" }),
            output("output-3", { status: "unresolved", message: "No record at this commit for the reference.", optimus: optimusFailure({ code: "REVISION_NOT_FOUND", stage: "project_state" }) }),
            output("output-4", available("output-4")),
          ],
          observations: [
            answer("output-1", { value: false }),
            answer("output-2", { availability: "unavailable", reason: "The analyst endpoint returned no answer." }),
            answer("output-3", { question_id: "q-lighthouse", value: "" }),
            { subject: { execution_id: "exec-7" }, question_id: "q-warnings", source: "run", availability: "available", value: 0 },
          ],
          lesson: "Matching 1024x1024 in both stages resolved it.",
          rubric,
        }),
    }),
  );

  const article = await openDetails(/Match the second-stage/);

  const first = within(await article.findByRole("region", { name: "Output output-1" }));
  expect(first.getByRole("img", { name: "Output output-1" })).toHaveAttribute("src", available("output-1").url);
  expect(first.getByText("Is a lighthouse visible? · output-1: No")).toBeVisible();
  const second = within(article.getByRole("region", { name: "Output output-2" }));
  expect(second.getByText("Image unavailable: mismatched")).toBeVisible();
  expect(second.queryByRole("img")).toBeNull();
  expect(second.getByText("Is a lighthouse visible? · output-2: Unavailable (The analyst endpoint returned no answer.)")).toBeVisible();
  const third = within(article.getByRole("region", { name: "Output output-3" }));
  expect(third.getByText("Image not resolved.")).toBeVisible();
  expect(third.getByText("refusal REVISION_NOT_FOUND")).toBeVisible();
  expect(third.getByText("No record at this commit for the reference.")).toBeVisible();
  expect(third.getByText("Name a commit Optimus wrote.")).toBeVisible();
  expect(third.getByText("Is a lighthouse visible? · output-3: Empty answer")).toBeVisible();
  const fourth = within(article.getByRole("region", { name: "Output output-4" }));
  expect(fourth.getByRole("img", { name: "Output output-4" })).toBeVisible();
  expect(fourth.getByText("No observations.")).toBeVisible();
  expect(article.getByText("How many warnings were logged?: 0")).toBeVisible();
  expect(article.getByText("Set the second-stage latent size to 1024x1024.")).toBeVisible();
  expect(article.getByText("Matching 1024x1024 in both stages resolved it.")).toBeVisible();
  expect(screen.queryByText(/\b(best|rank|ranked|eligible|accepted|qualified)\b/i)).toBeNull();
});

test.each(["missing", "unreadable", "unsupported", "mismatched"])("an image Optimus reports %s is shown as that, in Optimus's word", async (outcome) => {
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/records": () => recordsPage([change]),
      [RECORD]: () => recordDetail({ commit: change.commit, outputs: [output("output-1", { status: "unavailable", outcome })] }),
    }),
  );

  const article = await openDetails(/Match the second-stage/);

  expect(await article.findByText(`Image unavailable: ${outcome}`)).toBeVisible();
});

test("a card whose image file is missing and one whose analysis failed each show the reason and their other evidence, and neither shows a zero or an empty answer", async () => {
  const missing = recordCard({ commit: "1".repeat(40), request: "Image gone" });
  const failed = recordCard({ commit: "2".repeat(40), request: "Analysis failed", measurement_status: "unscored", summaries: [] });
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/records": () => recordsPage([missing, failed]),
      [`GET /api/project/records/${missing.commit}`]: () =>
        recordDetail({
          commit: missing.commit,
          request: { instruction: "Image gone", context: null },
          outputs: [output("output-1", { status: "unavailable", outcome: "missing" })],
          observations: [answer("output-1", { value: true })],
          lesson: "The lighthouse reads clearly.",
        }),
      [`GET /api/project/records/${failed.commit}`]: () =>
        recordDetail({
          commit: failed.commit,
          request: { instruction: "Analysis failed", context: null },
          measurement_status: "unscored",
          outputs: [output("output-1", available("output-1", failed.commit))],
          observations: [answer("output-1", { availability: "unavailable", reason: "The analyst endpoint was unreachable." })],
          summaries: [],
          lesson: null,
          lesson_absent_reason: "No requested measurement succeeded.",
          rubric,
        }),
    }),
  );

  const gone = await openDetails("Image gone");
  const analysis = await openDetails("Analysis failed");

  expect(await gone.findByText("Image unavailable: missing")).toBeVisible();
  expect(gone.getByText("The lighthouse reads clearly.")).toBeVisible();
  expect(await analysis.findByText("Is a lighthouse visible? · output-1: Unavailable (The analyst endpoint was unreachable.)")).toBeVisible();
  expect(analysis.getByRole("img", { name: "Output output-1" })).toBeVisible();
  expect(analysis.getByText("Not scored.")).toBeVisible();
  expect(analysis.getByText("No lesson: No requested measurement succeeded.")).toBeVisible();
  for (const card of [gone, analysis]) {
    expect(card.queryByText(/^0(\.0+)?$/)).toBeNull();
    expect(card.queryByText(/Empty answer/)).toBeNull();
  }
});

test("a try of an exploration shows its images the way a change does", async () => {
  const entry = recordCard({ kind: "optimization_end", commit: "c".repeat(40), optimization_id: "opt-4", state: "finished_unapplied", request: undefined, summaries: undefined, measurement_status: undefined, counts: undefined });
  const tried = "5".repeat(40);
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/records": () => recordsPage([entry]),
      "GET /api/project/explorations/opt-4": () => explorationDetail(),
      [`GET /api/project/records/${tried}`]: () => recordDetail({ commit: tried, kind: "optimization_try", outputs: [output("output-1", available("output-1", tried))] }),
    }),
  );

  const member = within(await screen.findByRole("article", { name: "Try try-5" }));
  await userEvent.click(member.getByRole("button", { name: /Details/ }));

  expect(await member.findByRole("img", { name: "Output output-1" })).toHaveAttribute("src", available("output-1", tried).url);
});

test("a refused card shows Optimus's category and code with its message and guidance on that card, and the other cards still open", async () => {
  const other = recordCard({ commit: "3".repeat(40), request: "Another change" });
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/records": () => recordsPage([change, other]),
      [RECORD]: () => optimusRefusal(`${change.commit} is not a commit Optimus wrote.`, { code: "INFRASTRUCTURE_UNAVAILABLE", category: "halt", guidance: "Start the render server and open the card again." }, 502),
      [`GET /api/project/records/${other.commit}`]: () => recordDetail({ commit: other.commit, request: { instruction: "Another change", context: null }, intervention: "Add a grain node." }),
    }),
  );

  const refused = await openDetails(/Match the second-stage/);
  const fine = await openDetails("Another change");

  expect(await refused.findByText("halt INFRASTRUCTURE_UNAVAILABLE")).toBeVisible();
  expect(refused.getByText(`${change.commit} is not a commit Optimus wrote.`)).toBeVisible();
  expect(refused.getByText("Start the render server and open the card again.")).toBeVisible();
  expect(await fine.findByText("Add a grain node.")).toBeVisible();
});

test("a refused exploration says so inside its own card, with its goal still shown", async () => {
  const goal = "Cut the execution time.";
  const entry = recordCard({ kind: "optimization_start", commit: "c".repeat(40), optimization_id: "opt-4", state: "unfinished", goal, request: undefined, summaries: undefined, measurement_status: undefined, counts: undefined });
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/records": () => recordsPage([entry]),
      "GET /api/project/explorations/opt-4": () => optimusRefusal("No optimization has the ID opt-4.", { code: "OPTIMIZATION_NOT_FOUND", stage: "project_state" }),
    }),
  );

  const article = within(await screen.findByRole("article", { name: "Exploration opt-4" }));

  expect(await article.findByText("refusal OPTIMIZATION_NOT_FOUND")).toBeVisible();
  expect(article.getByText("No optimization has the ID opt-4.")).toBeVisible();
  expect(article.getByText(goal)).toBeVisible();
});

test("a refused history read says so with Optimus's category and code, message and guidance", async () => {
  renderStudio(
    workspaceRoutes({
      "GET /api/project/branches/main/records": () => optimusRefusal("No branch main in this project.", { code: "BRANCH_NOT_FOUND", stage: "project_state" }),
    }),
  );

  expect(await screen.findByText("refusal BRANCH_NOT_FOUND")).toBeVisible();
  expect(screen.getByText("No branch main in this project.")).toBeVisible();
  expect(screen.getByText("Name a commit Optimus wrote.")).toBeVisible();
});
