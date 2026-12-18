import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

const DEFAULT_PORT = 5199;
const ENTRY = "/demo.html";

function demoPort(): number {
  const text = process.env.STUDIO_DEMO_PORT;
  if (text === undefined || text === "") return DEFAULT_PORT;
  const port = Number(text);
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error(`STUDIO_DEMO_PORT must be a port number, not "${text}".`);
  return port;
}

/** Addresses Vite and the page's own modules are served from; every other path without a file extension is a page address. */
const ASSET_PREFIXES = ["/@", "/__", "/src/", "/node_modules/"];

/**
 * The demo server has one page. Any page address, including a refresh deep inside the app, answers with the demo entry whatever
 * the request accepts; the regular entry is never served from here. It also says where to open the demo.
 */
function demoOnly(port: number): Plugin {
  return {
    name: "trellis-demo-only",
    configureServer(server) {
      server.middlewares.use((request, _response, next) => {
        const path = (request.url ?? "").split("?")[0] ?? "";
        const page = (request.method === "GET" || request.method === "HEAD") && !ASSET_PREFIXES.some((prefix) => path.startsWith(prefix)) && !/\.[^/]+$/.test(path);
        if (page || path === "/index.html") request.url = ENTRY;
        next();
      });
      server.printUrls = () => console.log(`Trellis Studio demo (browser only, loopback only): http://127.0.0.1:${port}${ENTRY}`);
    },
  };
}

const port = demoPort();

export default defineConfig({
  plugins: [react(), demoOnly(port)],
  server: { host: "127.0.0.1", port, strictPort: true },
});
