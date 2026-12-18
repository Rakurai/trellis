import { glassed, rained } from "./effects";
import { illustrate } from "./pictures";

const start = illustrate({ composition: "composition-harbor", palette: "palette-dusk", texture: null, grain: 0 });
const drawing = (src: string) => decodeURIComponent(src.slice(src.indexOf(",") + 1));

test("each effect draws over the starting picture and keeps it underneath", () => {
  const plain = drawing(start);
  for (const made of [glassed(start, "reeded"), glassed(start, "wavy"), rained(start, 3)]) {
    expect(made).not.toBe(start);
    expect(drawing(made).startsWith(plain.slice(0, plain.lastIndexOf("</svg>")))).toBe(true);
  }
});

test("effects stacked on one picture never share an identifier, so each keeps its own gradient", () => {
  const stacked = drawing(glassed(glassed(start, "frosted"), "smoked"));
  const ids = [...stacked.matchAll(/ id="(fx-[^"]+)"/g)].map((found) => found[1]);
  expect(ids.length).toBeGreaterThanOrEqual(2);
  expect(new Set(ids).size).toBe(ids.length);
});

test("a picture that is not one of the demo's drawings is left as it is", () => {
  expect(glassed("https://example.test/picture.png", "reeded")).toBe("https://example.test/picture.png");
});
