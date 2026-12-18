import { illustrate, POOLS } from "./pictures";

const decode = (src: string) => decodeURIComponent(src.slice(src.indexOf(",") + 1));

test("an illustration is well-formed, says it is synthetic and follows each choice and the grain", () => {
  const ids = (role: string) => (POOLS[role] ?? []).map((picture) => picture.id);
  const base = { composition: ids("Composition")[0], palette: ids("Palette")[0], texture: ids("Texture")[0], grain: 0.25 };
  const first = illustrate(base);
  expect(illustrate(base)).toBe(first);
  const document = new DOMParser().parseFromString(decode(first), "image/svg+xml");
  expect(document.querySelector("parsererror")).toBeNull();
  expect(decode(first)).toContain("SYNTHETIC");

  const seen = new Set([first]);
  for (const id of ids("Composition").slice(1)) seen.add(illustrate({ ...base, composition: id }));
  for (const id of ids("Palette").slice(1)) seen.add(illustrate({ ...base, palette: id }));
  for (const id of ids("Texture").slice(1)) seen.add(illustrate({ ...base, texture: id }));
  seen.add(illustrate({ ...base, grain: 0.9 }));
  expect(seen.size).toBe(1 + 2 + 2 + 2 + 1);
});

test("a grain of zero draws no grain layer, and any other strength draws one", () => {
  const choices = { composition: undefined, palette: undefined, texture: undefined };
  expect(decode(illustrate({ ...choices, grain: 0 }))).not.toContain("film");
  expect(decode(illustrate({ ...choices, grain: 0.1 }))).toContain("film");
});
