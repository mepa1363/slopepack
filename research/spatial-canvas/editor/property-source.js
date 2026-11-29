// Expose only the single operator-selected archive to same-origin loopback requests.
import { createReadStream } from "node:fs";
import { stat } from "node:fs/promises";
export function propertySource(path) {
  const handle = async (request, response, next) => {
    if (request.url?.split("?")[0] !== "/__property/workspace") return next();
    const host = request.headers.host ?? "";
    const local = /^(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$/i.test(host);
    const peer = request.socket.remoteAddress;
    const loopback = ["::1", "127.0.0.1", "::ffff:127.0.0.1"].includes(peer);
    if (
      !loopback ||
      !local ||
      !["GET", "HEAD"].includes(request.method) ||
      request.headers["sec-fetch-site"] === "cross-site" ||
      (request.headers.origin && request.headers.origin !== "http://" + host)
    ) {
      response.writeHead(403).end();
      return;
    }
    try {
      if (!path) throw Error("unconfigured");
      const info = await stat(path);
      if (!info.isFile()) throw Error("unavailable");
      response.writeHead(200, {
        "Content-Type": "application/octet-stream",
        "Content-Length": info.size,
        "Cache-Control": "private, no-store",
        "Cross-Origin-Resource-Policy": "same-origin",
        "X-Content-Type-Options": "nosniff",
        "Access-Control-Allow-Origin": "http://" + host,
      });
      if (request.method === "HEAD") response.end();
      else
        createReadStream(path)
          .on("error", () => response.destroy())
          .pipe(response);
    } catch {
      response.writeHead(404, { "Cache-Control": "no-store" }).end();
    }
  };
  return {
    name: "local-property-workspace",
    configureServer(server) {
      server.middlewares.use(handle);
    },
    configurePreviewServer(server) {
      server.middlewares.use(handle);
    },
  };
}
