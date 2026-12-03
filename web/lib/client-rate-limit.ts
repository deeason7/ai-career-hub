import { createHmac } from "node:crypto";
import { isIP } from "node:net";

export const PROXY_CLIENT_HEADER = "x-careerhub-proxy-client";

export function signProxyClient(request: Request, secret: string | undefined, path: string) {
  const ip = request.headers.get("x-vercel-forwarded-for");
  if (!secret || !/^[0-9a-f]{64}$/.test(secret) || !ip || !isIP(ip)) return;

  const key = Buffer.from(secret, "hex");
  const client = createHmac("sha256", key).update("rate-limit-client\n" + ip).digest("hex");
  const timestamp = Math.floor(Date.now() / 1000);
  const proof = createHmac("sha256", key)
    .update(["rate-limit-proof", timestamp, client, request.method, path].join("\n"))
    .digest("hex");
  return `${timestamp}:${client}:${proof}`;
}
