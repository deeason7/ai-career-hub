import { PROXY_CLIENT_HEADER, signProxyClient } from "./client-rate-limit.ts";
import { httpOrigin, isolatedPreview, previewTokenHeader } from "./preview.ts";
import { createReadinessProbe, isJson } from "./readiness.ts";

type Environment = Readonly<Record<string, string | undefined>>;

const ACCESS_COOKIE = "careerhub_access";
const REFRESH_COOKIE = "careerhub_refresh";
const JSON_TYPE = "application/json";
const MULTIPART = "multipart/form-data";
const REQUEST_TIMEOUT_MS = 12_000;
const AI_REQUEST_TIMEOUT_MS = 55_000;
const SMALL_BODY_LIMIT = 256 * 1024;
const UPLOAD_BODY_LIMIT = (5 * 1024 + 64) * 1024;
const UUID = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const JWT = /^[\w-]+\.[\w-]+\.[\w-]+$/;
const localReadiness = createReadinessProbe();
const hostedReadiness = createReadinessProbe(Date.now, true);
const signedReadiness = createReadinessProbe(Date.now, true, true);
const revokedRefresh = "Token has been revoked. Please log in again.";
const refreshRejections = new Set([
  "No refresh token provided.",
  "Invalid or expired refresh token. Please log in again.",
  revokedRefresh,
  "User account not found or inactive.",
]);

type Route = {
  upstream: string;
  method: string;
  kind?: "register" | "login" | "refresh" | "logout";
  bodyType?: string;
  queryKeys?: string[];
  timeoutMs?: number;
  pdf?: boolean;
};

function matchRoute(request: Request, path: string[]): Route | undefined {
  const method = request.method;
  if (path.length === 2 && path[0] === "session") {
    if (path[1] === "me" && method === "GET") return { upstream: "/auth/me", method };
    if (method !== "POST") return;
    if (path[1] === "register") return { upstream: "/auth/register", method, kind: "register", bodyType: JSON_TYPE };
    if (path[1] === "login") {
      return { upstream: "/auth/login", method, kind: "login", bodyType: "application/x-www-form-urlencoded" };
    }
    if (path[1] === "refresh" || path[1] === "logout") {
      return { upstream: "/auth/" + path[1], method, kind: path[1] };
    }
  }

  const [resource, item, action, version, revisionAction] = path;
  const upstream = "/" + path.join("/");
  if (path.length === 1 && method === "GET" && ["jobs", "resumes", "cover-letters"].includes(resource)) {
    return {
      upstream: upstream + "/", method,
      queryKeys: resource === "jobs" ? ["skip", "limit", "status_filter"] : ["skip", "limit"],
    };
  }
  if (resource === "jobs") {
    if (path.length === 1 && method === "POST") return { upstream: "/jobs/", method, bodyType: JSON_TYPE };
    if (path.length === 2 && UUID.test(item) && (method === "PATCH" || method === "DELETE")) {
      return { upstream, method, bodyType: method === "PATCH" ? JSON_TYPE : undefined };
    }
  }
  if (resource === "resumes") {
    if (path.length === 2 && item === "upload" && method === "POST") {
      return { upstream, method, bodyType: MULTIPART, timeoutMs: AI_REQUEST_TIMEOUT_MS };
    }
    if (path.length === 2 && UUID.test(item) && (method === "GET" || method === "DELETE")) {
      return { upstream, method };
    }
    if (path.length === 3 && UUID.test(item) && action === "activate" && method === "PUT") {
      return { upstream, method };
    }
  }
  if (resource === "analysis" || resource === "agent" || resource === "cover-letters") {
    const submit = { analysis: "job-match", agent: "analyze", "cover-letters": "generate" }[resource];
    if (path.length === 2 && item === submit && method === "POST") {
      return { upstream, method, bodyType: JSON_TYPE, timeoutMs: AI_REQUEST_TIMEOUT_MS };
    }
    if (path.length === 3 && item === "task" && UUID.test(action) && method === "GET") {
      return { upstream, method };
    }
  }
  if (resource === "cover-letters" && UUID.test(item)) {
    if (path.length === 2 && method === "GET") return { upstream, method };
    if (path.length === 3 && method === "GET" && (action === "pdf" || action === "revisions")) {
      return { upstream, method, pdf: action === "pdf" };
    }
    if (path.length === 3 && action === "refine" && method === "POST") {
      return { upstream, method, bodyType: JSON_TYPE };
    }
    if (path.length === 5 && action === "revisions" && /^[1-9][0-9]{0,8}$/.test(version)
      && revisionAction === "activate" && method === "POST") {
      return { upstream, method };
    }
  }
}

function routeQuery(url: string, keys: string[] = []) {
  if (!keys.length) return "";
  const incoming = new URL(url).searchParams;
  const query = new URLSearchParams();
  for (const key of keys) {
    const value = incoming.get(key);
    if (value !== null) query.set(key, value);
  }
  return query.size ? "?" + query : "";
}

async function readBoundedBody(request: Request, limit: number, signal: AbortSignal) {
  if (Number(request.headers.get("content-length")) > limit) return undefined;
  if (!request.body) return new Uint8Array();

  const reader = request.body.getReader();
  const bytes = new Uint8Array(limit);
  const cancel = () => { void reader.cancel().catch(() => undefined); };
  signal.addEventListener("abort", cancel, { once: true });
  let size = 0;
  try {
    while (true) {
      signal.throwIfAborted();
      const { done, value } = await reader.read();
      signal.throwIfAborted();
      if (done) return bytes.subarray(0, size);
      if (size + value.byteLength > limit) {
        cancel();
        return undefined;
      }
      bytes.set(value, size);
      size += value.byteLength;
    }
  } finally {
    signal.removeEventListener("abort", cancel);
    reader.releaseLock();
  }
}

function webOrigin(request: Request, env: Environment) {
  if (env.CAREER_HUB_WEB_ORIGIN) return httpOrigin(env.CAREER_HUB_WEB_ORIGIN, Boolean(env.VERCEL));
  if (env.VERCEL_ENV === "production") return;
  if (env.VERCEL && env.VERCEL_URL) return httpOrigin("https://" + env.VERCEL_URL, true);
  if (!env.VERCEL) return new URL(request.url).origin;
}

function readCookie(request: Request, name: string): string | undefined {
  const pairs = request.headers.get("cookie")?.split(";") ?? [];
  const token = pairs.map((pair) => pair.trim()).find((pair) => pair.startsWith(name + "="))?.slice(name.length + 1);
  return token && JWT.test(token) ? token : undefined;
}

function sessionCookie(name: string, value: string, maxAge: number, secure: boolean) {
  const path = name === REFRESH_COOKIE ? "/api/session" : "/api";
  return name + "=" + value + "; Path=" + path + "; Max-Age=" + maxAge
    + "; HttpOnly; SameSite=Lax" + (secure ? "; Secure" : "");
}

function accessLifetime(token: string): number {
  try {
    const data = JSON.parse(Buffer.from(token.split(".")[1], "base64url").toString());
    const lifetime = data.exp - Math.floor(Date.now() / 1000);
    if (Number.isFinite(lifetime)) return Math.max(0, Math.min(Math.floor(lifetime), 86_400));
  } catch {
    // FastAPI authenticates every use of this token. The local value only caps cookie age.
  }
  return 3600;
}

function issuedRefresh(headers: Headers) {
  const header = headers.getSetCookie().find((value) => value.startsWith("refresh_token="));
  const [, token] = /^refresh_token=([\w.-]+)(?:;|$)/.exec(header ?? "") ?? [];
  if (!token || !JWT.test(token)) return;
  const maxAge = Number(/(?:^|;\s*)Max-Age=(\d+)(?:;|$)/i.exec(header ?? "")?.[1]);
  return { token, maxAge: Number.isFinite(maxAge) ? Math.min(maxAge, 604_800) : 604_800 };
}

function fail(headers: Headers, status: number, error: string, message: string) {
  return Response.json({ error, message }, { status, headers });
}

function upstreamFailure(upstream: Response, headers: Headers) {
  const retryAfter = upstream.headers.get("retry-after");
  if (retryAfter && /^\d{1,4}$/.test(retryAfter)) headers.set("retry-after", retryAfter);
  const messages: Record<number, [string, string]> = {
    400: ["invalid_request", "Check the information you entered."],
    401: ["unauthorized", "Sign in to continue."],
    403: ["forbidden", "This account cannot perform that action."],
    404: ["not_found", "This item could not be found."],
    409: ["conflict", "This change conflicts with an existing record."],
    413: ["payload_too_large", "This request exceeds the upload size limit."],
    415: ["invalid_request", "This request has an unsupported format."],
    422: ["invalid_request", "Check the information you entered."],
    429: ["rate_limited", "Too many requests. Wait a moment and try again."],
  };
  const message = messages[upstream.status];
  if (message) return fail(headers, upstream.status, message[0], message[1]);
  return fail(headers, 503, "api_unavailable", "The Career Hub API is temporarily unavailable. Try again shortly.");
}

export async function handleApi(
  request: Request,
  path: string[],
  env: Environment = process.env,
  send: typeof fetch = fetch,
): Promise<Response> {
  const headers = new Headers({
    "cache-control": "private, no-store",
    "x-request-id": crypto.randomUUID(),
  });
  const staging = isolatedPreview(env);
  const readOnly = env.VERCEL_ENV === "preview" && !staging;
  const requireProxy = !readOnly && env.VERCEL && (env.CAREER_HUB_PROXY_KEY || env.VERCEL_ENV === "production");
  const readiness = requireProxy ? signedReadiness : (env.VERCEL ? hostedReadiness : localReadiness);
  const upstreamOrigin = staging?.origin ?? httpOrigin(env.CAREER_HUB_API_ORIGIN, Boolean(env.VERCEL));
  const outgoing = new Headers({ accept: JSON_TYPE });
  if (staging) outgoing.set(previewTokenHeader, staging.token);
  if (request.method === "GET" && path.length === 1 && path[0] === "readiness") {
    const webConfigured = env.VERCEL_ENV !== "production" || Boolean(webOrigin(request, env));
    const proof = requireProxy ? signProxyClient(request, env.CAREER_HUB_PROXY_KEY, "/health/warm") : undefined;
    const probe: typeof fetch = proof ? (url, options) => {
      const probeHeaders = new Headers(options?.headers);
      if (url === upstreamOrigin + "/health/warm") probeHeaders.set(PROXY_CLIENT_HEADER, proof);
      return send(url, { ...options, headers: probeHeaders });
    } : send;
    const result = upstreamOrigin && webConfigured && (!requireProxy || proof)
      ? await readiness.check(upstreamOrigin, probe, outgoing)
      : { status: "misconfigured" };
    if (result.status !== "ready") headers.set("retry-after", "5");
    return Response.json(result, { status: result.status === "ready" ? 200 : 503, headers });
  }
  if (readOnly) {
    return fail(headers, 403, "read_only_preview", "This preview permits API health checks only.");
  }
  const route = matchRoute(request, path);
  if (!route) return fail(headers, 404, "not_found", "This endpoint could not be found.");
  if (route.pdf) outgoing.set("accept", "application/pdf");

  const origin = webOrigin(request, env);
  if (route.method !== "GET" && (!origin || request.headers.get("origin") !== origin)) {
    return fail(headers, 403, "invalid_origin", "This action must be made from the Career Hub website.");
  }

  const access = readCookie(request, ACCESS_COOKIE);
  const refresh = readCookie(request, REFRESH_COOKIE);
  const secure = Boolean(env.VERCEL) || Boolean(origin?.startsWith("https:"));
  const anonymous = route.kind === "register" || route.kind === "login";
  if (!anonymous && route.kind !== "logout" && (route.kind === "refresh" ? !refresh : !access)) {
    return fail(headers, 401, "unauthorized", "Sign in to continue.");
  }

  if (route.kind === "logout" && !access && !refresh) {
    clearSession(headers, secure);
    return new Response(null, { status: 204, headers });
  }

  if (!upstreamOrigin) {
    return fail(headers, 503, "api_unavailable", "The Career Hub API is unavailable.");
  }

  const upstreamPath = "/api/v1" + route.upstream;
  outgoing.set("x-request-id", headers.get("x-request-id")!);
  if (requireProxy) {
    const client = signProxyClient(request, env.CAREER_HUB_PROXY_KEY, upstreamPath);
    if (!client) {
      return fail(headers, 503, "proxy_unavailable", "The Career Hub connection is temporarily unavailable.");
    }
    outgoing.set(PROXY_CLIENT_HEADER, client);
  }
  if (access && !anonymous && route.kind !== "refresh") outgoing.set("authorization", "Bearer " + access);
  if (refresh && (route.kind === "refresh" || route.kind === "logout")) outgoing.set("cookie", "refresh_token=" + refresh);

  try {
    const signal = AbortSignal.timeout(route.timeoutMs ?? REQUEST_TIMEOUT_MS);
    let body: BodyInit | undefined;
    if (route.bodyType) {
      const contentType = request.headers.get("content-type");
      if (!contentType || contentType.split(";")[0].trim().toLowerCase() !== route.bodyType) {
        return fail(headers, 415, "invalid_request", "This request has an unsupported format.");
      }
      const upload = route.bodyType === MULTIPART;
      const bytes = await readBoundedBody(request, upload ? UPLOAD_BODY_LIMIT : SMALL_BODY_LIMIT, signal);
      if (!bytes) return fail(headers, 413, "payload_too_large", "This request exceeds the upload size limit.");
      // Preserve the multipart boundary and exact bytes across the proxy.
      outgoing.set("content-type", upload ? contentType : route.bodyType);
      body = upload ? bytes : new TextDecoder().decode(bytes);
    }

    const upstream = await send(upstreamOrigin + upstreamPath + routeQuery(request.url, route.queryKeys), {
      method: route.method,
      headers: outgoing,
      body,
      redirect: "error",
      cache: "no-store",
      signal,
    });
    if (upstream.status === 401) {
      const detail = isJson(upstream) ? (await upstream.json().catch(() => null))?.detail : null;
      if (typeof detail !== "string" || (route.kind === "refresh" && !refreshRejections.has(detail))) {
        readiness.invalidate(upstreamOrigin);
        return fail(headers, 503, "api_unavailable", "The Career Hub API is temporarily unavailable.");
      }
      if (route.kind === "refresh") {
        // Another response may already have set cookies for the rotated session.
        if (detail === revokedRefresh) return fail(headers, 401, "refresh_revoked", "Sign in to continue.");
        clearSession(headers, secure);
      }
    }
    if (upstream.status >= 500) readiness.invalidate(upstreamOrigin);
    if (!upstream.ok) return upstreamFailure(upstream, headers);

    if (route.kind === "logout") {
      clearSession(headers, secure);
      return new Response(null, { status: 204, headers });
    }
    if (route.pdf) {
      if (upstream.headers.get("content-type")?.split(";")[0].trim().toLowerCase() !== "application/pdf" || !upstream.body) {
        return fail(headers, 502, "invalid_download", "The API did not return a PDF.");
      }
      headers.set("content-type", "application/pdf");
      headers.set("content-disposition", 'attachment; filename="cover-letter.pdf"');
      headers.set("x-content-type-options", "nosniff");
      return new Response(upstream.body, { status: upstream.status, headers });
    }
    if (upstream.status === 204) return new Response(null, { status: 204, headers });

    const payload = await upstream.json();
    if (route.kind === "login" || route.kind === "refresh") {
      const token = payload?.access_token;
      const nextRefresh = issuedRefresh(upstream.headers);
      if (typeof token !== "string" || !JWT.test(token) || !nextRefresh) {
        return fail(headers, 502, "invalid_session", "The API could not establish a session.");
      }
      headers.append("set-cookie", sessionCookie(ACCESS_COOKIE, token, accessLifetime(token), secure));
      headers.append("set-cookie", sessionCookie(REFRESH_COOKIE, nextRefresh.token, nextRefresh.maxAge, secure));
      return Response.json({ ok: true }, { headers });
    }
    return Response.json(payload, { status: upstream.status, headers });
  } catch {
    readiness.invalidate(upstreamOrigin);
    return fail(headers, 503, "api_unavailable", "The Career Hub API is temporarily unavailable. Try again shortly.");
  }
}

function clearSession(headers: Headers, secure: boolean) {
  headers.append("set-cookie", sessionCookie(ACCESS_COOKIE, "", 0, secure));
  headers.append("set-cookie", sessionCookie(REFRESH_COOKIE, "", 0, secure));
}
