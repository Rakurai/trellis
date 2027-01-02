import { renderProject as render } from "./renderProject";
import {expect,it} from "vitest";
import {screen,within} from "@testing-library/react";
import {Answers,Summaries,Usage} from "./RunEvidence";
import type {Change} from "./studio";

const question={id:"width",type:"integer",method:"measure",text:"Image width",unit:"px",scope:"sample"} as const;

it("shows combined reductions with their definition, unit and distinct subject coverage",()=>{
  const definition={id:"medianWidth",question:"width",operation:"median"} as const;
  const result={question,summary:definition,value:288,available:1,total:2,missing:1};
  render(<Summaries results={[{question,scope:"sample",subjects:[],question_ids:["width"],coverage:{total:2,available:1,missing:1},summaries:[{comparison:0,definition,result}]}]}/>);
  const row = within(screen.getByRole("row", { name: /median of Image width/ }));
  expect(row.getByText("288 px")).toBeInTheDocument();
  expect(row.getByText("1 of 2 answered")).toBeInTheDocument();
  expect(row.getByText("1 missing")).toBeInTheDocument();
});

it("keeps a summary that could not be computed as its error rather than a number",()=>{
  const definition={id:"medianWidth",question:"width",operation:"median"} as const;
  render(<Summaries results={[{question,scope:"sample",subjects:[],question_ids:["width"],coverage:{total:2,available:0,missing:2},summaries:[{comparison:0,definition,error:"no numeric answers"}]}]}/>);
  expect(screen.getByText(/no numeric answers/)).toBeInTheDocument();
  expect(screen.queryByText("0 px")).toBeNull();
  expect(screen.getByText(/0 of 2/)).toBeInTheDocument();
  expect(screen.getByText(/2 missing/)).toBeInTheDocument();
});

it("keeps a newer unsuccessful attempt visible beside the latest value, and never reads an unanswered subject as zero",()=>{
  const subjects=[
    {subject:{kind:"sample",id:"s1"},state:"value",answer:{id:"a1",value:512,at:"2026-01-01T00:00:00Z"},
      newer_unavailable:[{id:"a2",unavailable:"judge timed out",at:"2026-01-01T00:05:00Z"}]},
    {subject:{kind:"sample",id:"s2"},state:"unanswered",answer:null,newer_unavailable:[]},
  ];
  const change={combined:[{question,scope:"sample",subjects,summaries:[]}]} as unknown as Change;
  render(<><Answers change={change} kind="sample" id="s1" detailed={false}/><Answers change={change} kind="sample" id="s2" detailed={false}/></>);
  expect(screen.getByText("512 px")).toBeInTheDocument();
  expect(screen.getByText(/newer attempt unavailable.*judge timed out/)).toBeInTheDocument();
  expect(screen.getByText("no answer")).toBeInTheDocument();
});

it("lists each usage entry by operation or role without inventing absent measurements",()=>{
  render(<Usage items={[{role:"judge",model:"m1",input_tokens:10,output_tokens:4},{role:"construct"}]}/>);
  const judge = screen.getByText(/judge/);
  expect(judge).toHaveTextContent("m1");
  expect(judge).toHaveTextContent(/\b10\s*in(?:put)?\b/i);
  expect(judge).toHaveTextContent(/\b4\s*out(?:put)?\b/i);
  expect(screen.getByText(/construct/)).not.toHaveTextContent(/\d/);
});

it("keeps counts and fractions dimensionless while preserving the measured threshold", () => {
  const count = {id:"n", question:"width", operation:"count"} as const;
  const fraction = {id:"wide", question:"width", operation:"fraction", predicate:{op:"ge", value:200}} as const;
  const coverage = {total:3, available:2, missing:1};
  render(<Summaries results={[{question, scope:"sample", subjects:[], question_ids:["width"], coverage, summaries:[
    {comparison:0, definition:count, result:{question, summary:count, value:2, ...coverage}},
    {comparison:1, definition:fraction, result:{question, summary:fraction, value:0.5, ...coverage}},
  ]}]}/>);
  expect(screen.getByText("2")).toBeInTheDocument();
  expect(screen.getByText("0.5")).toBeInTheDocument();
  expect(screen.getByText(/200 px/)).toBeInTheDocument();
});
