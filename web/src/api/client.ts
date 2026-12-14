import createClient from "openapi-fetch";
import type { paths } from "./schema";

export type ApiClient = ReturnType<typeof createApiClient>;

/** The typed client for the studio API; `fetch` is injectable for tests. */
export function createApiClient(options: { baseUrl?: string; fetch?: typeof globalThis.fetch } = {}) {
  return createClient<paths>({ baseUrl: options.baseUrl ?? window.location.origin, fetch: options.fetch });
}
