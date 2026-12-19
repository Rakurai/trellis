/** The studio's own words for a failure, or the fallback when the body is not the studio's error shape. */
export function failureMessage(error: unknown, fallback: string): string {
  if (typeof error === "object" && error !== null && "error" in error) {
    const { error: body } = error;
    if (typeof body === "object" && body !== null && "message" in body && typeof body.message === "string") {
      return body.message;
    }
  }
  return fallback;
}

/** The studio's name for a failure (`target_moved`), or null when the body is not the studio's error shape. */
export function failureKind(error: unknown): string | null {
  if (typeof error === "object" && error !== null && "error" in error) {
    const { error: body } = error;
    if (typeof body === "object" && body !== null && "kind" in body && typeof body.kind === "string") return body.kind;
  }
  return null;
}
