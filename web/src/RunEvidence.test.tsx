import { renderProject as render } from "./renderProject";
import {expect,it} from "vitest";
import {screen} from "@testing-library/react";
import {Answers,Summaries,Usage} from "./RunEvidence";
import type {Change} from "./studio";

const question={id:"width",type:"integer",method:"measure",text:"Image width",unit:"px",scope:"sample"} as const;

it("shows combined reductions with their definition, unit and distinct subject coverage",()=>{
  const definition={id:"medianWidth",question:"width",operation:"median"} as const;
  const result={question,summary:definition,value:288,available:1,total:2,missing:1};
  render(<Summaries results={[{question,scope:"sample",subjects:[],question_ids:["width"],coverage:{total:2,available:1,missing:1},summaries:[{comparison:0,definition,result}]}]}/>);
  expect(screen.getByText("288 px")).toBeInTheDocument();
  expect(screen.getByText(/median of Image width · 1 of 2 available · 1 missing/)).toBeInTheDocument();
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
  expect(screen.getByText(/newer attempt unavailable — judge timed out/)).toBeInTheDocument();
  expect(screen.getByText("no answer")).toBeInTheDocument();
});

it("lists each usage entry by operation or role without inventing absent measurements",()=>{
  render(<Usage items={[{role:"judge",model:"m1",input_tokens:10,output_tokens:4},{role:"construct"}]}/>);
  expect(screen.getByText("judge · m1 · 10 in / 4 out tokens")).toBeInTheDocument();
  expect(screen.getByText("construct")).toBeInTheDocument();
});
