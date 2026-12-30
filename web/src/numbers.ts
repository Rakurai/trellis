/** Lossless integer transport for JSON that carries 64-bit seeds.
 *
 * `JSON.parse` rounds an integer literal above 2^53 to the nearest double, so 9007199254740993 becomes
 * 9007199254740992. This module reads the literal's source text (the reviver `context.source` of modern JSON) and
 * writes it back with `JSON.rawJSON`. Both are available in Chromium and Node 26.
 */

declare global {
  interface JSON {
    rawJSON(text: string): object;
    isRawJSON(value: unknown): boolean;
  }
}

const INTEGER_LITERAL = /^-?\d+$/;

/** How an integer literal that a double cannot hold is returned.
 *
 * - `string`: its decimal text. Right for state from the server, where a seed that large is shown and edited as text
 *   and sent back as a decimal string.
 * - `raw`: a raw JSON number that `stringifyExact` writes back as a number. Right for text the operator typed, such
 *   as a JSON Patch, where `18446744073709551615` is a number and `"18446744073709551615"` is a string.
 */
export type LargeIntegers = "string" | "raw" | "state";

export interface ParseOptions {
  largeIntegers?: LargeIntegers;
}

function rawSupport(): JSON {
  if (typeof JSON.rawJSON !== "function") {
    throw new Error("This browser cannot keep large integers exact. Use a current Chromium.");
  }
  return JSON;
}

/** Parse JSON text, keeping every integer literal outside the safe range exact.
 *
 * Quoted strings are never touched. Safe integers and non-integer numbers parse as ordinary numbers.
 */
export function parseExact(text: string, options: ParseOptions = {}): unknown {
  const mode = options.largeIntegers ?? "string";
  return JSON.parse(text, (_key: string, value: unknown, context?: { source?: string }) => {
    if (typeof value !== "number" || Number.isSafeInteger(value)) return value;
    const source = context?.source;
    if (source === undefined) {
      // A runtime without `context.source` cannot say whether a rounded value was a large integer.
      if (Number.isInteger(value)) throw new Error("This browser cannot keep large integers exact. Use a current Chromium.");
      return value;
    }
    if (!INTEGER_LITERAL.test(source)) return value;
    return (mode === "string" || (mode==="state" && _key==="start")) ? source : rawSupport().rawJSON(source);
  });
}

/** Serialize a value, writing raw numbers and bigints as exact JSON integers and strings as quoted strings. */
export function stringifyExact(value: unknown, space?: number): string {
  const text = JSON.stringify(
    value,
    (_key: string, item: unknown) => (typeof item === "bigint" ? rawSupport().rawJSON(item.toString()) : item),
    space,
  );
  // `JSON.stringify` yields undefined, not text, for a bare undefined or function.
  return text ?? "null";
}
