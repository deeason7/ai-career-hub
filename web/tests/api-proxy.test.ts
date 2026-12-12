import assert from "node:assert/strict";
import test from "node:test";
import { handleApi } from "../lib/api-proxy.ts";
import { api, ApiError } from "../lib/client.ts";
import { previewTokenHeader, readinessOnlyPreview } from "../lib/preview.ts";

const url = "https://career.example";
const env = {
  VERCEL: "1",
  CAREER_HUB_API_ORIGIN: "https://api.example",
  CAREER_HUB_WEB_ORIGIN: url,
};
const id = "1b1a1a8e-ad3b-41a9-a172-76308d82a3d1";
const access = "access.payload.signature";
const refresh = "refresh.payload.signature";
const unexpected: typeof fetch = async () => assert.fail("The request should not reach the API");

function write(path: string, init: RequestInit = {}) {
  return new Request(url + "/api/" + path, {
    ...init,
    method: init.method ?? "POST",
    headers: { origin: url, ...init.headers },
  });
}

test("login keeps tokens in host-scoped HttpOnly cookies", async () => {
  const response = await handleApi(write("session/login", {
    body: new URLSearchParams({ username: "example@example.test", password: "synthetic" }),
  }), ["session", "login"], env, async (target, outgoing) => {
    assert.equal(target, "https://api.example/api/v1/auth/login");
    assert.equal(outgoing?.method, "POST");
    assert.match(String(outgoing?.body), /username=example%40example.test/);
    return Response.json({ access_token: access }, {
      headers: { "set-cookie": "refresh_token=" + refresh + "; Max-Age=86400; Path=/api/v1/auth; HttpOnly" },
    });
  });
  assert.deepEqual(await response.json(), { ok: true });
  assert.equal(response.headers.get("cache-control"), "private, no-store");
  assert.equal(response.headers.getSetCookie().length, 2);
  assert.match(response.headers.getSetCookie()[0], /Path=\/api;.*HttpOnly; SameSite=Lax; Secure/);
  assert.match(response.headers.getSetCookie()[1], /Path=\/api\/session; Max-Age=86400;.*HttpOnly; SameSite=Lax; Secure/);
});

test("refresh forwards only the intended refresh cookie and preserves it on provider failure", async () => {
  const response = await handleApi(write("session/refresh", {
    headers: { cookie: "careerhub_refresh=" + refresh + "; analytics=hidden" },
  }), ["session", "refresh"], env, async (target, outgoing) => {
    assert.equal(target, "https://api.example/api/v1/auth/refresh");
    assert.equal(new Headers(outgoing?.headers).get("cookie"), "refresh_token=" + refresh);
    return new Response("<html>Starting Space</html>", { status: 503 });
  });
  assert.equal(response.status, 503);
  assert.equal(response.headers.getSetCookie().length, 0);
  assert.equal((await response.json()).error, "api_unavailable");
});

test("refresh clears cookies only for a FastAPI authentication rejection", async () => {
  function run(reply: Response) {
    return handleApi(write("session/refresh", {
      headers: { cookie: "careerhub_refresh=" + refresh },
    }), ["session", "refresh"], env, async () => reply);
  }

  const provider = await run(new Response("<html>Provider auth screen</html>", { status: 401 }));
  assert.equal(provider.status, 503);
  assert.deepEqual(provider.headers.getSetCookie(), []);

  const generic = await run(Response.json({ detail: "Hosting authentication required." }, { status: 401 }));
  assert.equal(generic.status, 503);
  assert.deepEqual(generic.headers.getSetCookie(), []);

  const expired = await run(Response.json({ detail: "Invalid or expired refresh token. Please log in again." }, { status: 401 }));
  assert.equal(expired.status, 401);
  assert.equal(expired.headers.getSetCookie().length, 2);
  assert(expired.headers.getSetCookie().every((cookie) => cookie.includes("Max-Age=0")));
});

test("a revoked refresh response preserves cookies from a concurrent rotation", async () => {
  const response = await handleApi(write("session/refresh", {
    headers: { cookie: "careerhub_refresh=" + refresh },
  }), ["session", "refresh"], env, async () =>
    Response.json({ detail: "Token has been revoked. Please log in again." }, { status: 401 }));
  assert.equal(response.status, 401);
  assert.deepEqual(response.headers.getSetCookie(), []);
  assert.equal((await response.json()).error, "refresh_revoked");
});

test("the client rechecks the session before retrying a request after revoked refresh", async (context) => {
  const viewer = { id, email: "example@example.test" };
  const requests: [string, Response][] = [
    ["/api/resumes", Response.json({}, { status: 401 })],
    ["/api/session/me", Response.json({}, { status: 401 })],
    ["/api/session/refresh", Response.json({ error: "refresh_revoked" }, { status: 401 })],
    ["/api/session/me", Response.json(viewer)],
    ["/api/resumes", Response.json([])],
  ];
  context.mock.method(globalThis, "fetch", async (input: Parameters<typeof fetch>[0]) => {
    const request = requests.shift();
    assert.ok(request);
    assert.equal(input, request[0]);
    return request[1];
  });

  assert.deepEqual(await api("resumes"), []);
  assert.deepEqual(requests, []);
});

test("the client treats revoked refresh as unauthenticated when the session is still absent", async (context) => {
  const requests: [string, Response][] = [
    ["/api/resumes", Response.json({}, { status: 401 })],
    ["/api/session/me", Response.json({}, { status: 401 })],
    ["/api/session/refresh", Response.json({ error: "refresh_revoked" }, { status: 401 })],
    ["/api/session/me", Response.json({}, { status: 401 })],
  ];
  context.mock.method(globalThis, "fetch", async (input: Parameters<typeof fetch>[0]) => {
    const request = requests.shift();
    assert.ok(request);
    assert.equal(input, request[0]);
    return request[1];
  });

  await assert.rejects(() => api("resumes"), (error) => error instanceof ApiError && error.status === 401);
  assert.deepEqual(requests, []);
});

test("logout revokes upstream then clears both cookies", async () => {
  const response = await handleApi(write("session/logout", {
    headers: { cookie: "careerhub_access=" + access + "; careerhub_refresh=" + refresh },
  }), ["session", "logout"], env, async (target, outgoing) => {
    const headers = new Headers(outgoing?.headers);
    assert.equal(target, "https://api.example/api/v1/auth/logout");
    assert.equal(headers.get("authorization"), "Bearer " + access);
    assert.equal(headers.get("cookie"), "refresh_token=" + refresh);
    return new Response(null, { status: 204 });
  });
  assert.equal(response.status, 204);
  assert(response.headers.getSetCookie().every((cookie) => cookie.includes("Max-Age=0")));
});

test("tracker updates preserve PATCH and use the server session", async () => {
  const response = await handleApi(write("jobs/" + id, {
    method: "PATCH",
    body: JSON.stringify({ status: "applied" }),
    headers: { "content-type": "application/json", cookie: "careerhub_access=" + access, authorization: "Bearer fake" },
  }), ["jobs", id], env, async (target, outgoing) => {
    assert.equal(target, "https://api.example/api/v1/jobs/" + id);
    assert.equal(outgoing?.method, "PATCH");
    assert.equal(outgoing?.redirect, "error");
    assert.equal(new Headers(outgoing?.headers).get("authorization"), "Bearer " + access);
    return Response.json({ id, status: "applied" });
  });
  assert.equal(response.status, 200);
  assert.equal((await response.json()).status, "applied");
});

test("tracker collection uses the API's canonical slash and forwards known query options only", async () => {
  const request = new Request(url + "/api/jobs?limit=25&ignore=other", { headers: { cookie: "careerhub_access=" + access } });
  const response = await handleApi(request, ["jobs"], env, async (target) => {
    assert.equal(target, "https://api.example/api/v1/jobs/?limit=25");
    return Response.json([]);
  });
  assert.equal(response.status, 200);
});

test("tracker forwards create and delete statuses", async () => {
  const cookie = "careerhub_access=" + access;
  const created = await handleApi(write("jobs", {
    body: JSON.stringify({ company: "Example", role: "Engineer" }),
    headers: { "content-type": "application/json", cookie },
  }), ["jobs"], env, async (target, outgoing) => {
    assert.equal(target, "https://api.example/api/v1/jobs/");
    assert.equal(outgoing?.method, "POST");
    return Response.json({ id }, { status: 201 });
  });
  assert.equal(created.status, 201);
  assert.deepEqual(await created.json(), { id });

  const deleted = await handleApi(write("jobs/" + id, {
    method: "DELETE", headers: { cookie },
  }), ["jobs", id], env, async (target, outgoing) => {
    assert.equal(target, "https://api.example/api/v1/jobs/" + id);
    assert.equal(outgoing?.method, "DELETE");
    return new Response(null, { status: 204 });
  });
  assert.equal(deleted.status, 204);
  assert.equal(await deleted.text(), "");
});

test("registration uses the public auth route and does not forward session credentials", async () => {
  const user = { email: "sample@example.test", password: "Synthetic-12345", full_name: "Sample User" };
  const response = await handleApi(write("session/register", {
    body: JSON.stringify(user),
    headers: { "content-type": "application/json", cookie: "careerhub_access=" + access },
  }), ["session", "register"], env, async (target, outgoing) => {
    assert.equal(target, "https://api.example/api/v1/auth/register");
    assert.equal(outgoing?.method, "POST");
    assert.deepEqual(JSON.parse(String(outgoing?.body)), user);
    assert.equal(new Headers(outgoing?.headers).get("authorization"), null);
    return Response.json({ email: user.email, full_name: user.full_name }, { status: 201 });
  });
  assert.equal(response.status, 201);
  assert.deepEqual(await response.json(), { email: user.email, full_name: user.full_name });
});

test("applicant routes preserve the API's methods, accepted tasks and query allowlist", async () => {
  const cases = [
    ["GET", "resumes?skip=0&limit=4&unused=ignore", "resumes/?skip=0&limit=4", 200],
    ["GET", "resumes/" + id, "resumes/" + id, 200],
    ["PUT", `resumes/${id}/activate`, `resumes/${id}/activate`, 200],
    ["DELETE", `resumes/${id}`, `resumes/${id}`, 204],
    ["POST", "analysis/job-match", "analysis/job-match", 202],
    ["POST", "agent/analyze", "agent/analyze", 202],
    ["GET", `analysis/task/${id}`, `analysis/task/${id}`, 200],
    ["GET", `agent/task/${id}`, `agent/task/${id}`, 200],
    ["GET", "cover-letters?limit=6&unused=ignore", "cover-letters/?limit=6", 200],
    ["POST", "cover-letters/generate", "cover-letters/generate", 202],
    ["GET", `cover-letters/task/${id}`, `cover-letters/task/${id}`, 200],
    ["GET", `cover-letters/${id}`, `cover-letters/${id}`, 200],
    ["POST", `cover-letters/${id}/refine`, `cover-letters/${id}/refine`, 202],
    ["GET", `cover-letters/${id}/revisions`, `cover-letters/${id}/revisions`, 200],
    ["POST", `cover-letters/${id}/revisions/1/activate`, `cover-letters/${id}/revisions/1/activate`, 200],
  ] as const;
  for (const [method, path, expected, status] of cases) {
    const request = write(path, {
      method,
      headers: { "content-type": "application/json", cookie: "careerhub_access=" + access },
      body: method === "POST" ? "{}" : undefined,
    });
    const response = await handleApi(request, path.split("?")[0].split("/"), env, async (target, outgoing) => {
      assert.equal(target, "https://api.example/api/v1/" + expected);
      assert.equal(outgoing?.method, method);
      assert.equal(new Headers(outgoing?.headers).get("authorization"), "Bearer " + access);
      return status === 204 ? new Response(null, { status }) : Response.json({ task_id: id }, { status });
    });
    assert.equal(response.status, status, path);
  }
});

test("multipart upload preserves the data and boundary for a 5 MiB résumé", async () => {
  const bytes = new Uint8Array(5 * 1024 * 1024);
  bytes[0] = 0xff;
  bytes[bytes.length - 1] = 0xfa;
  const form = new FormData();
  form.set("name", "Example résumé");
  form.set("file", new File([bytes], "resume.pdf", { type: "application/pdf" }));
  const request = write("resumes/upload", {
    body: form,
    headers: { cookie: "careerhub_access=" + access },
  });
  const response = await handleApi(request, ["resumes", "upload"], env, async (target, outgoing) => {
    assert.equal(target, "https://api.example/api/v1/resumes/upload");
    const headers = new Headers(outgoing?.headers);
    assert.equal(headers.get("content-type"), request.headers.get("content-type"));
    const copied = await new Response(outgoing?.body, { headers }).formData();
    assert.equal(copied.get("name"), "Example résumé");
    const document = copied.get("file");
    assert(document instanceof File);
    assert.equal(document.name, "resume.pdf");
    assert.deepEqual(new Uint8Array(await document.arrayBuffer()), bytes);
    return Response.json({ id }, { status: 201 });
  });
  assert.equal(response.status, 201);
});

test("bounds JSON and multipart before forwarding and preserves upstream upload rejections", async () => {
  const cookie = "careerhub_access=" + access;
  const largeJson = write("analysis/job-match", {
    body: "x".repeat(256 * 1024 + 1), headers: { "content-type": "application/json", cookie },
  });
  assert.equal((await handleApi(largeJson, ["analysis", "job-match"], env, unexpected)).status, 413);

  const upload = () => write("resumes/upload", {
    body: "multipart fixture",
    headers: { "content-type": "multipart/form-data; boundary=fixture", cookie },
  });
  for (const status of [413, 415]) {
    const upstream = await handleApi(upload(), ["resumes", "upload"], env,
      async () => Response.json({ detail: "provider detail" }, { status }));
    assert.equal(upstream.status, status);
    assert.doesNotMatch(await upstream.text(), /provider detail/);
  }
  const oversized = upload();
  oversized.headers.set("content-length", String(6 * 1024 * 1024));
  assert.equal((await handleApi(oversized, ["resumes", "upload"], env, unexpected)).status, 413);
});

test("the upload deadline includes reading the request body", async (t) => {
  const timeout = new AbortController();
  t.mock.method(AbortSignal, "timeout", () => timeout.signal);
  let cancelled = false;
  const body = new ReadableStream<Uint8Array>({ cancel() { cancelled = true; } });
  const request = write("resumes/upload", {
    body, duplex: "half",
    headers: { "content-type": "multipart/form-data; boundary=fixture", cookie: "careerhub_access=" + access },
  } as RequestInit & { duplex: "half" });
  const pending = handleApi(request, ["resumes", "upload"], env, unexpected);
  timeout.abort();
  assert.equal((await pending).status, 503);
  assert.equal(cancelled, true);
});

test("authenticated PDF downloads stream a private attachment and reject the wrong media type", async () => {
  const path = ["cover-letters", id, "pdf"];
  const request = () => write(path.join("/"), {
    method: "GET", headers: { cookie: "careerhub_access=" + access },
  });
  const pdf = new Uint8Array([0x25, 0x50, 0x44, 0x46, 0xff]);
  const response = await handleApi(request(), path, env, async (target, outgoing) => {
    assert.equal(target, "https://api.example/api/v1/" + path.join("/"));
    assert.equal(new Headers(outgoing?.headers).get("accept"), "application/pdf");
    return new Response(pdf, { headers: { "content-type": "application/pdf" } });
  });
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("content-type"), "application/pdf");
  assert.equal(response.headers.get("cache-control"), "private, no-store");
  assert.match(response.headers.get("content-disposition")!, /^attachment;/);
  assert.deepEqual(new Uint8Array(await response.arrayBuffer()), pdf);
  assert.equal((await handleApi(request(), path, env, async () => new Response("HTML"))).status, 502);
});

test("applicant endpoints require a session and exact supported route shape", async () => {
  const cookie = "careerhub_access=" + access;
  const upload = write("resumes/upload");
  assert.equal((await handleApi(upload, ["resumes", "upload"], env, unexpected)).status, 401);
  const foreign = write("resumes/upload", { headers: { origin: "https://other.example", cookie } });
  assert.equal((await handleApi(foreign, ["resumes", "upload"], env, unexpected)).status, 403);

  for (const [method, path] of [
    ["GET", "analysis/task/not-a-uuid"],
    ["GET", `cover-letters/${id}/pdf/extra`],
    ["POST", `cover-letters/${id}/revisions/0/activate`],
    ["PUT", `cover-letters/${id}/revisions/1/activate`],
  ]) {
    const request = write(path, { method, headers: { cookie } });
    assert.equal((await handleApi(request, path.split("/"), env, unexpected)).status, 404);
  }
});

test("foreign-origin writes and unrelated upstream routes are rejected locally", async () => {
  const foreign = await handleApi(write("session/logout", { headers: { origin: "https://other.example" } }), ["session", "logout"], env, unexpected);
  const other = await handleApi(write("admin/lifecycle"), ["admin", "lifecycle"], env, unexpected);
  assert.equal(foreign.status, 403);
  assert.equal(other.status, 404);
});

test("missing production API configuration does not fall back to a live URL", async () => {
  const response = await handleApi(write("session/login"), ["session", "login"], {
    VERCEL: "1", CAREER_HUB_WEB_ORIGIN: url,
  }, unexpected);
  assert.equal(response.status, 503);
});

test("Vercel signs the client identity for FastAPI using its ingress IP", async (t) => {
  t.mock.method(Date, "now", () => 1_800_000_000_000);
  const production = { ...env, VERCEL_ENV: "production", CAREER_HUB_PROXY_KEY: "12".repeat(32) };
  const request = write("session/login", {
    body: new URLSearchParams({ username: "account@example.test", password: "synthetic" }),
    headers: {
      "x-vercel-forwarded-for": "192.0.2.15",
      "x-forwarded-for": "192.0.2.20",
      "x-careerhub-proxy-client": "browser-value",
    },
  });
  const response = await handleApi(request, ["session", "login"], production, async (_, outgoing) => {
    const headers = new Headers(outgoing?.headers);
    assert.equal(headers.get("x-forwarded-for"), null);
    assert.equal(headers.get("x-vercel-forwarded-for"), null);
    assert.equal(headers.get("x-careerhub-proxy-client"),
      "1800000000:3dbb8a674291c99850ca08ad272386d6f46c9cd1194aed3eca6a5a1e4530c985:"
      + "77677f923af0a6299cc0006e65ec6994ce97147ec3b7943001b20e6d67135c8c");
    return Response.json({ detail: "Incorrect credentials" }, { status: 401 });
  });
  assert.equal(response.status, 401);
});

test("production fails closed without authenticated client attribution", async () => {
  const production = { ...env, VERCEL_ENV: "production" };
  for (const [key, ip] of [[undefined, "192.0.2.15"], ["12".repeat(32), "192.0.2.15, 192.0.2.20"]]) {
    const request = write("session/login", { headers: { "x-vercel-forwarded-for": ip! } });
    const response = await handleApi(request, ["session", "login"], {
      ...production, CAREER_HUB_PROXY_KEY: key,
    }, unexpected);
    assert.equal(response.status, 503);
    assert.equal((await response.json()).error, "proxy_unavailable");
  }
});

test("Vercel previews permit only health checks until a distinct API is configured", async () => {
  const web = "https://careerhub-preview.vercel.app";
  const env = { VERCEL: "1", VERCEL_ENV: "preview", VERCEL_URL: "careerhub-preview.vercel.app", CAREER_HUB_API_ORIGIN: "https://deeason-careerhub.hf.space" };
  const login = () => new Request(web + "/api/session/login", {
    method: "POST",
    headers: {
      origin: web, "content-type": "application/x-www-form-urlencoded", [previewTokenHeader]: "untrusted",
      "x-vercel-forwarded-for": "192.0.2.15",
    },
    body: "username=test",
  });
  const token = "a".repeat(64);
  const isolated = { ...env, CAREER_HUB_PREVIEW_API_ORIGIN: "https://preview-api.example", CAREER_HUB_PREVIEW_API_TOKEN: token };
  const invalid = [
    { CAREER_HUB_PREVIEW_API_ORIGIN: undefined },
    { CAREER_HUB_PREVIEW_API_ORIGIN: env.CAREER_HUB_API_ORIGIN + "/" },
    { CAREER_HUB_PREVIEW_API_ORIGIN: "https://deeason-careerhub.hf.space:443" },
    { CAREER_HUB_PREVIEW_API_ORIGIN: "https://deeason-careerhub.hf.space." },
    { CAREER_HUB_PREVIEW_API_ORIGIN: "https://preview-api.example/extra-path" },
    { CAREER_HUB_PREVIEW_API_ORIGIN: "https://user:password@preview-api.example" },
    { CAREER_HUB_PREVIEW_API_ORIGIN: "bad-url" },
    { CAREER_HUB_PREVIEW_API_TOKEN: undefined },
    { CAREER_HUB_PREVIEW_API_TOKEN: "malformed-token" },
    { CAREER_HUB_API_ORIGIN: undefined },
  ];
  for (const override of invalid) {
    const invalidEnv = { ...isolated, ...override };
    assert.equal(readinessOnlyPreview(invalidEnv), true);
    const result = await handleApi(login(), ["session", "login"], invalidEnv, unexpected);
    assert.equal(result.status, 403);
  }
  assert.equal(readinessOnlyPreview(isolated), false);
  const result = await handleApi(login(), ["session", "login"], isolated, async (url, init) => {
    assert.equal(url, "https://preview-api.example/api/v1/auth/login");
    assert.equal(new Headers(init?.headers).get(previewTokenHeader), token);
    assert.equal(init?.redirect, "error");
    return Response.json({ detail: "Incorrect credentials" }, { status: 401 });
  });
  assert.equal(result.status, 401);
  assert.equal(result.headers.has(previewTokenHeader), false);

  const production = {
    ...isolated, VERCEL_ENV: "production", CAREER_HUB_WEB_ORIGIN: web,
    CAREER_HUB_PROXY_KEY: "12".repeat(32),
  };
  assert.equal((await handleApi(login(), ["session", "login"], production, async (url, init) => {
    assert.equal(url, env.CAREER_HUB_API_ORIGIN + "/api/v1/auth/login");
    assert.equal(new Headers(init?.headers).has(previewTokenHeader), false);
    return Response.json({ detail: "Incorrect credentials" }, { status: 401 });
  })).status, 401);
});
