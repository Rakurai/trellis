// Vitest 5.1 and jsdom 31 disagree in two places that break any multipart upload in a test, so the studio
// fake could never receive a file: Vitest cannot read a jsdom File's bytes (jsdom moved the private path it
// uses), and Node parses a multipart body into the global `File`, which is jsdom's. This builds the request
// body from the same bytes with Node's own types and lets Node parse with its own `File`. A browser needs neither.
import { Blob as NodeBlob, File as NodeFile } from "node:buffer";
import { createRequire } from "node:module";

const { implForWrapper } = createRequire(import.meta.url)("jsdom/lib/generated/idl/webidl2js-internals.js") as {
  implForWrapper: (wrapper: unknown) => { _bytes: Uint8Array } | undefined;
};
const NodeFormData = (await new Response(new URLSearchParams({ a: "b" })).formData()).constructor as new () => FormData;
const PatchedRequest = globalThis.Request;

globalThis.Request = class extends PatchedRequest {
  constructor(input: RequestInfo | URL, init?: RequestInit) {
    const body = init?.body;
    if (body instanceof window.FormData) {
      const converted = new NodeFormData();
      body.forEach((value, key) => {
        const bytes = value instanceof window.File ? implForWrapper(value)?._bytes : undefined;
        if (value instanceof window.File && bytes)
          converted.append(key, new NodeBlob([bytes], { type: value.type }) as unknown as Blob, value.name);
        else converted.append(key, value);
      });
      super(input, { ...init, body: converted });
    } else super(input, init);
  }

  override async formData(): Promise<FormData> {
    const jsdomFile = globalThis.File;
    globalThis.File = NodeFile as unknown as typeof File;
    try {
      const parsed = await super.formData();
      const form = new window.FormData();
      for (const [key, value] of parsed.entries()) {
        if (typeof value === "string") form.append(key, value);
        else form.append(key, new jsdomFile([await value.arrayBuffer()], value.name, { type: value.type }));
      }
      return form;
    } finally {
      globalThis.File = jsdomFile;
    }
  }
};
