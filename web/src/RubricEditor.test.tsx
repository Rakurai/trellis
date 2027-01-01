import { renderProject as render } from "./renderProject";
import { expect, it, vi } from "vitest";
import { fireEvent, screen } from "@testing-library/react";
import type { Schema } from "./studio";
import { RubricEditor, normalize } from "./RubricEditor";

const questions = [{ id: "q", text:"", type: "boolean", scope: "output", method: "judge" }];
const summary = { id: "s", question: "q", operation: "fraction" };

it("saves equals true immediately when a Boolean fraction is selected", () => {
  const onChange = vi.fn();
  const rubric = { questions, summaries: [{ ...summary, operation: "count" }] };
  render(<RubricEditor rubric={rubric} disabled={false} errors={[]} onChange={onChange} />);
  fireEvent.mouseDown(screen.getByRole("combobox", { name: "Operation" }));
  fireEvent.click(screen.getByRole("option", { name: "fraction" }));
  expect(onChange).toHaveBeenCalledWith({
    questions, summaries: [{ ...summary, predicate: { op: "eq", value: true } }],
  });
});

it("resets numeric thresholds for Boolean questions and preserves an explicit false comparison", () => {
  const explicit = { ...summary, id: "other", predicate: { op: "ne", value: false } };
  expect(normalize(questions, [{ ...summary, predicate: { op: "ge", value: 4 } }, explicit]).summaries)
    .toEqual([{ ...summary, predicate: { op: "eq", value: true } }, explicit]);
});

it("keeps two predicates independently editable while typing a shared prefix", () => {
  const methods: Schema["CatalogMethod"][] = [{name:"visual_predicate", description:"Test", scope:"output", evidence:"Image",
    parameters:[{name:"text",type:"text",required:true}],
    outputs:[{id:"answer",method:"judge",type:"boolean",scope:"output",text:""}]}];
  const entries = ["one", "two"].map(id => ({ id, text: "Kite", method: "judge", type: "boolean", scope: "output" }));
  const onChange = vi.fn();
  render(<RubricEditor methods={methods} rubric={{questions:entries}} disabled={false} errors={[]} onChange={onChange} />);
  fireEvent.change(screen.getAllByRole("textbox")[1]!, { target:{value:"Kite and hills"} });
  const result = onChange.mock.calls[0]?.[0];
  expect(result.questions.map((q: { text: string }) => q.text)).toEqual(["Kite", "Kite and hills"]);
});

it("removing a sibling statistic keeps the unscored output, reference and both predicate summaries", () => {
  const methods: Schema["CatalogMethod"][] = [
    { name:"statistics", description:"Statistics", evidence:"Image", scope:"output", parameters:[],
      outputs:["mean","spread"].map(id => ({ id, scope:"output", method:"measure", measurement:id, type:"number", text:id })) },
    { name:"predicate", description:"Predicate", evidence:"Image", scope:"output",
      parameters:[{ name:"text", type:"text", required:true }, {name:"reference", type:"reference", required:false}],
      outputs:[{ id:"answer", scope:"output", method:"judge", type:"boolean", text:"" }] },
  ];
  const image={location:"project",path:"ref.png"};
  const judged={...questions[0],text:"Kite?",parameters:{reference:image}};
  const statistics=methods[0]!.outputs;
  const kept=[{...summary,predicate:{op:"eq",value:true}},{...summary,id:"count",operation:"count"}];
  const rubric={questions:[...statistics,judged],summaries:[...kept,{id:"s3",question:"spread",operation:"range"}]};
  const onChange=vi.fn();
  render(<RubricEditor methods={methods} rubric={rubric} disabled={false} onChange={onChange} errors={[]}/>);
  expect(screen.getByRole("img",{name:"Reference"})).toHaveAttribute("src","/api/file?path=ref.png&project=%2Fexample&still=true");
  fireEvent.click(screen.getByRole("checkbox",{name:"Spread"}));
  expect(onChange).toHaveBeenCalledWith({questions:[statistics[0],judged],summaries:kept});
});

it("protects inherited questions and summaries, including unknown methods, yet allows additions", () => {
  const unknown = { id: "u", text:"", type: "number", scope: "output", method: "mystery", measurement: "m" };
  const inherited = { questions: [questions[0]!, unknown], summaries: [{ ...summary, operation: "count" }] };
  const added = { id: "q2", type: "boolean", scope: "output", method: "judge" };
  const onChange = vi.fn();
  render(<RubricEditor rubric={{ questions: [...inherited.questions, added], summaries: inherited.summaries }} inherited={inherited}
    disabled={false} errors={[]} onChange={onChange} />);
  expect(screen.queryByRole("button", { name: "Remove question q" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Remove question u" })).toBeNull();
  expect(screen.getByRole("button", { name: "Remove summary s" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Remove question q2" })).toBeEnabled();
  fireEvent.click(screen.getAllByRole("button", { name: "Add summary" })[0]!);
  expect(onChange.mock.calls[0]?.[0].summaries.map((s: { id: string }) => s.id)).toEqual(["s", "s2"]);
});
