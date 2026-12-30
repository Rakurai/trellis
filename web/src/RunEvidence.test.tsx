import {expect,it} from "vitest";
import {render,screen} from "@testing-library/react";
import {Summaries} from "./RunEvidence";

it("shows combined reductions with their definition, unit and distinct subject coverage",()=>{
  const question={id:"width",text:"Image width",unit:"px"};
  const definition={id:"medianWidth",question:"width",operation:"median"};
  const result={value:288,available:1,total:2,missing:1};
  render(<Summaries results={[{question,summaries:[{definition,result}]}]} rubric={{questions:[question],summaries:[definition]}}/>);
  expect(screen.getByText("288 px")).toBeInTheDocument();
  expect(screen.getByText(/median of Image width · 1 of 2 available · 1 missing/)).toBeInTheDocument();
});
