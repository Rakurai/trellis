import { describe, expect, it } from "vitest";
import { parseExact, stringifyExact } from "./numbers";

const BEYOND_SAFE = "9007199254740993";
const UINT64_MAX = "18446744073709551615";

describe("parseExact for server state", () => {
  it("keeps a seed above 2^53 as its exact decimal text", () => {
    const state = parseExact(`{"start":${BEYOND_SAFE},"count":4,"seeds":[${UINT64_MAX},7]}`);

    expect(state).toEqual({ start: BEYOND_SAFE, count: 4, seeds: [UINT64_MAX, 7] });
  });

  it("leaves safe integers, fractions and quoted strings unchanged", () => {
    const state = parseExact(`{"a":9007199254740991,"b":0.5,"c":"${BEYOND_SAFE}","d":-3}`);

    expect(state).toEqual({ a: 9007199254740991, b: 0.5, c: BEYOND_SAFE, d: -3 });
  });

  it("keeps a large negative integer exact", () => {
    expect(parseExact(`[-${BEYOND_SAFE}]`)).toEqual([`-${BEYOND_SAFE}`]);
  });
});

describe("operator text with raw large integers", () => {
  it("writes a numeric seed back as a number and a quoted seed as a string", () => {
    const patch = `[{"op":"replace","path":"/seed","value":${UINT64_MAX}},{"op":"replace","path":"/note","value":"${UINT64_MAX}"}]`;

    const text = stringifyExact(parseExact(patch, { largeIntegers: "raw" }));

    expect(text).toBe(patch);
  });

  it("does not round 9007199254740993 on the way through", () => {
    const text = stringifyExact(parseExact(`{"seed":${BEYOND_SAFE}}`, { largeIntegers: "raw" }), 0);

    expect(text).toBe(`{"seed":${BEYOND_SAFE}}`);
  });
});

describe("stringifyExact", () => {
  it("writes a bigint as a JSON integer", () => {
    expect(stringifyExact({ seed: BigInt(UINT64_MAX) })).toBe(`{"seed":${UINT64_MAX}}`);
  });

  it("sends a state seed string as a quoted decimal string", () => {
    expect(stringifyExact({ start: parseExact(`${BEYOND_SAFE}`) })).toBe(`{"start":"${BEYOND_SAFE}"}`);
  });

  it("indents when asked", () => {
    expect(stringifyExact({ a: 1 }, 2)).toBe('{\n  "a": 1\n}');
  });
});
