import { afterEach, describe, expect, it, vi } from "vitest";
import { fieldsOf, getState, studioQueries, send, StudioFailure, upload } from "./studio";

const BEYOND_SAFE = "9007199254740993";

const reply = (body: string, status = 200) => new Response(body, { status, headers: { "Content-Type": "application/json" } });
const stubFetch = (response: Response | (() => Response)) => {
  const fetchStub = vi.fn<typeof fetch>(() => Promise.resolve(typeof response === "function" ? response() : response));
  vi.stubGlobal("fetch", fetchStub);
  return fetchStub;
};
const sentRequest = (fetchStub: ReturnType<typeof stubFetch>) => {
  const input = fetchStub.mock.calls[0]?.[0];
  if (!(input instanceof Request)) throw new Error("expected a Request");
  return input;
};

afterEach(() => vi.unstubAllGlobals());

describe("state", () => {
  it("submits the exact edited integer after two workflow refreshes", async () => {
    const client = studioQueries();
    const key = ["state"];
    for (const seed of [BEYOND_SAFE, "9007199254740994"]) {
      stubFetch(reply(`{"tabs":[{"draft":{"source":{"kind":"edits","edits":[{"op":"replace","path":"/1/inputs/seed","value":${seed}}]}}}]}`));
      await client.fetchQuery({queryKey:key, queryFn:({signal})=>getState(signal)});
    }
    const draft = client.getQueryData<Awaited<ReturnType<typeof getState>>>(key)?.tabs[0]?.draft;
    if (!draft) throw new Error("missing draft");
    const request = stubFetch(reply('{"action":"submit","id":"c"}'));
    await send("/demo","submit",{tab:"a",draft});
    expect(await sentRequest(request).text()).toMatch(/"value"\s*:\s*9007199254740994\b/);
    client.clear();
  });
  it("keeps a seed start as text and every other number, string and boolean as sent", async () => {
    stubFetch(reply(`{"start":${BEYOND_SAFE},"seed":${BEYOND_SAFE},"count":4,"name":"${BEYOND_SAFE}","ready":true}`));

    const state = await getState(new AbortController().signal);

    expect(state).toMatchObject({ start: BEYOND_SAFE, count: 4, name: BEYOND_SAFE, ready: true });
    expect(JSON.stringify(state)).toContain(`"seed":${BEYOND_SAFE}`);
  });

  it("hands the browser's cancellation signal to the request", async () => {
    const controller = new AbortController();
    const fetchStub = stubFetch(reply("{}"));

    await getState(controller.signal);
    const request = sentRequest(fetchStub);
    expect(request.signal.aborted).toBe(false);
    controller.abort();

    expect(request.signal.aborted).toBe(true);
  });

  it("rejects when the browser cancels the request", async () => {
    vi.stubGlobal("fetch", (request: Request) => new Promise((_resolve, reject) => {
      request.signal.addEventListener("abort", () => reject(request.signal.reason));
    }));
    const controller = new AbortController();

    const pending = getState(controller.signal);
    controller.abort();

    await expect(pending).rejects.toMatchObject({ name: "AbortError" });
  });
});

describe("action", () => {
  it("sends exact numbers, strings and booleans with the project", async () => {
    const fetchStub = stubFetch(reply('{"ok":true}'));

    await send("p1", "create", { path: "/x", name: "n", adapter: "a", defaults: { seed: BigInt(BEYOND_SAFE), label: BEYOND_SAFE, on: false } });

    const request = sentRequest(fetchStub);
    expect(request.method).toBe("POST");
    expect(request.headers.get("Content-Type")).toBe("application/json");
    const text = await request.text();
    expect(text).toContain(`"seed":${BEYOND_SAFE}`);
    expect(JSON.parse(text)).toMatchObject({ action: "create", defaults: { label: BEYOND_SAFE, on: false } });
  });

  it("names the project for project actions and omits it for create and open_project", async () => {
    const fetchStub = stubFetch(() => reply('{"ok":true}'));

    await send("p1", "execute", { change: "c1", count: 2 });
    await send("p1", "open_project", { path: "/x" });

    expect(JSON.parse(await sentRequest(fetchStub).text())).toEqual({ action: "execute", change: "c1", count: 2, project: "p1" });
    const second = fetchStub.mock.calls[1]?.[0];
    expect(second instanceof Request && JSON.parse(await second.text())).toEqual({ action: "open_project", path: "/x" });
  });

  it.each([409, 422])("raises the server's field objections on %i", async (status) => {
    stubFetch(reply(JSON.stringify({ errors: [{ field: "defaults.count", message: "Too many." }] }), status));

    const failure = await send("p1", "execute", { change: "c1", count: 2 }).catch((error: unknown) => error);

    expect(failure).toBeInstanceOf(StudioFailure);
    expect(fieldsOf(failure)).toEqual([{ field: "defaults.count", message: "Too many." }]);
  });

  it("reports a non-JSON failure without losing the status in the request banner", async () => {
    stubFetch(new Response("<html>Bad Gateway</html>", { status: 502 }));

    const failure = await send("p1", "execute", { change: "c1", count: 2 }).catch((error: unknown) => error);

    expect(failure).toBeInstanceOf(Error);
    expect(failure).not.toBeInstanceOf(StudioFailure);
    expect(failure).toMatchObject({message:expect.stringContaining("502")});
    expect(fieldsOf(failure)).toMatchObject([{field:"request",message:expect.stringContaining("502")}]);
  });
});

describe("upload", () => {
  it("posts the file's bytes and the project as one multipart form", async () => {
    const fetchStub = stubFetch(reply('{"path":"uploads/a.png"}'));

    await upload(new File([new Uint8Array([1, 2, 3, 250])], "a.png", { type: "image/png" }), "p1");

    const init = fetchStub.mock.calls[0]?.[1];
    expect(fetchStub.mock.calls[0]?.[0]).toBe("/api/upload");
    expect(init?.method).toBe("POST");
    const form = init?.body;
    if (!(form instanceof FormData)) throw new Error("expected a form");
    const file = form.get("file");
    if (!(file instanceof File)) throw new Error("expected a file");
    expect(file.name).toBe("a.png");
    expect(new Uint8Array(await file.arrayBuffer())).toEqual(new Uint8Array([1, 2, 3, 250]));
    expect(form.get("project")).toBe("p1");
  });

  it("fails before sending when no project is open", async () => {
    const fetchStub = stubFetch(reply("{}"));

    const failure = await upload(new File(["x"], "a.png"), undefined).catch((error: unknown) => error);

    expect(fieldsOf(failure).map((entry) => entry.field)).toEqual(["project"]);
    expect(fetchStub).not.toHaveBeenCalled();
  });

  it("raises the server's objection to an upload", async () => {
    stubFetch(reply(JSON.stringify({ errors: [{ field: "file", message: "Not an image." }] }), 422));

    const failure = await upload(new File(["x"], "a.txt"), "p1").catch((error: unknown) => error);

    expect(fieldsOf(failure)).toEqual([{ field: "file", message: "Not an image." }]);
  });
});

it("streams a large original without wrapping it in multipart or trusting its advertised type", async () => {
  const original = new File(["still"], "large & bright.png", {type: "application/octet-stream"});
  Object.defineProperty(original, "size", {value: 64 * 1024 * 1024 + 1});
  const post = stubFetch(reply('{"id":"shared"}'));
  await upload(original, "/project");
  expect(post).toHaveBeenCalledWith("/api/upload-still?project=%2Fproject&name=large+%26+bright.png", {
    method: "POST", body: original,
  });
});
