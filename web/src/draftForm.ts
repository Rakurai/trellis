import type { ChangeForm, DraftEdit, FormAction, OpenCard } from "./queries";

type Record_ = Record<string, unknown>;

/** The draft as the browser edits it: the counts may be blank while the operator types. */
export type Form = Omit<DraftEdit, "sample_count" | "max_tries"> & { sample_count: number | null; max_tries: number | null };

/** The text and list fields the operator edits; a field holding unsaved text keeps it when the studio's draft changes. */
export const EDITABLE = [
  "change", "context", "sample_count", "files", "questions", "summaries", "controls", "reference", "inputs",
  "goal", "scope", "max_tries", "first_idea", "objective", "conditions",
] as const satisfies readonly (keyof Form)[];

const list = (value: unknown): Record_[] => (Array.isArray(value) ? (value as Record_[]) : []);
const record = (value: unknown): Record_ => (value !== null && typeof value === "object" && !Array.isArray(value) ? (value as Record_) : {});
const text = (value: unknown, fallback = ""): string => (typeof value === "string" ? value : fallback);

/** What the first save of a new draft holds: the form's defaults as Optimus gave them, with no instruction or goal yet. */
export function draftFromForm(form: ChangeForm, kind: FormAction = "change", source: string | null = null): DraftEdit {
  const { defaults } = form;
  const explore = kind !== "change";
  return {
    kind,
    source: kind === "integrate" ? source : null,
    conditions: list(defaults.conditions),
    change: explore ? "" : text(defaults.instruction),
    context: text(defaults.context),
    sample_count: typeof defaults.sample_count === "number" ? defaults.sample_count : 1,
    files: [],
    questions: list(defaults.questions),
    summaries: list(defaults.summaries),
    controls: record(defaults.controls),
    reference: typeof defaults.reference === "string" ? defaults.reference : null,
    inputs: record(defaults.inputs),
    goal: explore ? text(defaults.goal) : "",
    scope: explore ? text(defaults.scope) : "",
    max_tries: typeof defaults.max_tries === "number" ? defaults.max_tries : 1,
    first_idea: explore && typeof defaults.first_idea === "string" ? defaults.first_idea : null,
    objective: explore && defaults.objective !== null && typeof defaults.objective === "object" ? record(defaults.objective) : null,
  } as DraftEdit;
}

/** The form a stored card shows. */
export const formOf = (card: OpenCard): Form =>
  ({
    kind: card.kind,
    source: card.source ?? null,
    conditions: card.conditions,
    change: card.change,
    context: card.context,
    sample_count: card.sample_count,
    files: card.files.map(({ attachment, input }) => ({ attachment, input: input ?? null })),
    questions: card.questions,
    summaries: card.summaries,
    controls: card.controls,
    reference: card.reference ?? null,
    inputs: card.inputs,
    goal: card.goal,
    scope: card.scope,
    max_tries: card.max_tries,
    first_idea: card.first_idea ?? null,
    objective: card.objective ?? null,
  }) as Form;

/** What a save sends, or null while a count is blank. */
export const edited = (form: Form): DraftEdit | null => (form.sample_count === null || form.max_tries === null ? null : (form as unknown as DraftEdit));

/** Whether the draft has what Optimus needs before it will look at it: the instruction or the goal, scope and budget, a count, and every file placed. */
export function complete(form: Form): boolean {
  const kindOk = form.kind !== "change" ? form.goal.trim() !== "" && form.scope.trim() !== "" && form.max_tries !== null && form.max_tries >= 1 : form.change.trim() !== "";
  return kindOk && (form.kind !== "integrate" || (form.source ?? "") !== "") && form.sample_count !== null && form.files.every((file) => file.input !== null);
}

/** One plugin control, as the form's request schema declares it. */
export type ControlField = { name: string; label: string; type: string; choices: unknown[] | null; fixed: boolean; min?: number; max?: number; description?: string };

/** Follows a local `$ref` such as `#/$defs/Settings` inside the form's schema. */
function resolve(schema: Record_, root: Record_): Record_ {
  const ref = schema.$ref;
  if (typeof ref !== "string" || !ref.startsWith("#/")) return schema;
  const target = ref.slice(2).split("/").reduce<unknown>((at, key) => record(at)[key], root);
  return resolve(record(target), root);
}

/** The controls the schema of the request declares, with their choices and bounds; none when it declares no properties for them. */
export function controlFields(form: ChangeForm | undefined): ControlField[] {
  if (!form) return [];
  const root = record(form.fields);
  const controls = resolve(record(record(root.properties).controls), root);
  return Object.entries(record(controls.properties)).map(([name, raw]) => {
    const each = resolve(record(raw), root);
    const options = Array.isArray(each.enum) ? each.enum : each.const !== undefined ? [each.const] : null;
    return {
      name,
      label: text(each.title, name),
      type: text(each.type, "string"),
      choices: options,
      fixed: each.const !== undefined,
      min: typeof each.minimum === "number" ? each.minimum : undefined,
      max: typeof each.maximum === "number" ? each.maximum : undefined,
      description: typeof each.description === "string" ? each.description : undefined,
    };
  });
}
