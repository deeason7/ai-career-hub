import assert from "node:assert/strict";
import test from "node:test";
import { handleApi } from "../lib/api-proxy.ts";
import { previewTokenHeader } from "../lib/preview.ts";
import { createReadinessProbe } from "../lib/readiness.ts";
import { waitForApi } from "../lib/recovery.ts";
import type { RecoveryState } from "../lib/recovery.ts";

const healthy = {
  api: "ok",
  db: { status: "ok" },
  redis: { status: "ok" },
  vector: { status: "ok", backend: "qdrant" },
  semantic: { status: "ok" },
};
const origin = "https://backend.example";

function fakeHealth(warm: Record<string, unknown>, version = "4.4.3"): typeof fetch {
  return async (target, request) => {
    const path = new URL(String(target)).pathname;
    assert.equal(request?.redirect, "error");
    assert.equal(new Headers(request?.headers).has("cookie"), false);
    assert.equal(new Headers(request?.headers).has("authorization"), false);
    if (path === "/health") return Response.json({ status: "ok" });
    if (path === "/health/warm") return Response.json(warm);
    assert.equal(path, "/");
    return Response.json({ version });
  };
}

test("HTML, redirects and timeouts cannot establish process readiness", async () => {
  for (const send of [
    async () => new Response("<html>Starting the Space</html>", { status: 200 }),
    async () => Response.redirect("https://example.net/", 302),
    async () => { throw new DOMException("expired", "TimeoutError"); },
  ]) {
    assert.deepEqual(await createReadinessProbe().check(origin, send), { status: "waking" });
  }
});

test("reachable process reports degraded Redis, PostgreSQL, Qdrant or MiniLM", async () => {
  for (const name of ["db", "redis", "vector", "semantic"]) {
    const send = fakeHealth({ ...healthy, [name]: { status: "down", detail: "private provider data" } });
    assert.deepEqual(await createReadinessProbe().check(origin, send), { status: "degraded" });
  }
  const redisDisabled = fakeHealth({ ...healthy, redis: { status: "disabled" } });
  assert.deepEqual(await createReadinessProbe().check(origin, redisDisabled), { status: "degraded" });
});

test("only the known legacy release can omit semantic readiness", async () => {
  const { semantic: _missing, ...dependencies } = healthy;
  const check = createReadinessProbe();
  assert.deepEqual(await check.check(origin, fakeHealth(dependencies)), {
    status: "ready", semantic: "legacy-unverified",
  });
  assert.deepEqual(await check.check("https://different.example", fakeHealth(dependencies, "4.4.4")), {
    status: "degraded",
  });
});

test("parallel checks share a request and success expires and can be invalidated", async () => {
  let time = 0;
  let calls = 0;
  const check = createReadinessProbe(() => time);
  const send: typeof fetch = (url, request) => {
    calls++;
    return fakeHealth(healthy)(url, request);
  };

  const first = check.check(origin, send);
  assert.equal(first, check.check(origin, send));
  assert.deepEqual(await first, { status: "ready", semantic: "ok" });
  await check.check(origin, send);
  assert.equal(calls, 2);

  check.invalidate(origin);
  await check.check(origin, send);
  assert.equal(calls, 4);
  time = 20_001;
  await check.check(origin, send);
  assert.equal(calls, 6);
});

test("readiness route reports missing configuration without using a fallback API", async () => {
  const request = new Request("https://web.example/api/readiness");
  const result = await handleApi(request, ["readiness"], { VERCEL: "1" }, async () => {
    assert.fail("misconfigured route should not contact an upstream");
  });
  assert.equal(result.status, 503);
  assert.equal(result.headers.get("retry-after"), "5");
  assert.deepEqual(await result.json(), { status: "misconfigured" });
});

test("production readiness requires FastAPI to verify its client signature", async () => {
  const request = new Request("https://web.example/api/readiness", {
    headers: { "x-vercel-forwarded-for": "192.0.2.15" },
  });
  const env = {
    VERCEL: "1", VERCEL_ENV: "production", CAREER_HUB_API_ORIGIN: "https://signed-backend.example",
    CAREER_HUB_WEB_ORIGIN: "https://production.example", CAREER_HUB_PROXY_KEY: "12".repeat(32),
  };
  const unconfigured = await handleApi(request, ["readiness"], {
    ...env, CAREER_HUB_WEB_ORIGIN: undefined, VERCEL_URL: "staged-deploy.example",
  }, async () => assert.fail("Missing production origin should block the probe"));
  assert.equal(unconfigured.status, 503);
  assert.deepEqual(await unconfigured.json(), { status: "misconfigured" });
  for (const verdict of ["unverified", "ok"]) {
    const send: typeof fetch = (url, options) => {
      const isWarm = String(url).endsWith("/health/warm");
      assert.equal(new Headers(options?.headers).has("x-careerhub-proxy-client"), isWarm);
      return fakeHealth({ ...healthy, web_proxy: verdict })(url, options);
    };
    const response = await handleApi(request, ["readiness"], env, send);
    assert.equal(response.status, verdict === "ok" ? 200 : 503);
    assert.deepEqual(await response.json(), verdict === "ok"
      ? { status: "ready", semantic: "ok" }
      : { status: "misconfigured" });
  }
});

test("client waits through cold and degraded states using only readiness reads", async () => {
  const states: RecoveryState[] = [];
  const responses = [
    new Response("<html>Waking up</html>", { status: 503 }),
    Response.json({ status: "degraded" }, { status: 503 }),
    Response.json({ status: "ready", semantic: "ok" }),
  ];
  const result = await waitForApi(new AbortController().signal, (state) => states.push(state), {
    budget: 500, firstDelay: 1,
    send: async (target, request) => {
      assert.equal(target, "/api/readiness");
      assert.equal(request?.method ?? "GET", "GET");
      return responses.shift()!;
    },
  });
  assert.equal(result, true);
  assert.deepEqual(states, ["checking", "waking", "degraded"]);
  assert.equal(responses.length, 0);
});

test("client stops on cancellation, an invalid origin, or expiry", async () => {
  const controller = new AbortController();
  const states: RecoveryState[] = [];
  const result = await waitForApi(controller.signal, (state) => states.push(state), {
    send: async () => { controller.abort(); throw new DOMException("cancelled", "AbortError"); },
  });
  assert.equal(result, false);
  assert.deepEqual(states, ["checking"]);
  states.length = 0;

  const invalid = await waitForApi(new AbortController().signal, (state) => states.push(state), {
    send: async () => Response.json({ status: "misconfigured" }, { status: 503 }),
  });
  assert.equal(invalid, false);
  assert.deepEqual(states, ["checking", "misconfigured"]);
  states.length = 0;

  const expired = await waitForApi(new AbortController().signal, (state) => states.push(state), {
    budget: 20, firstDelay: 1_000,
    send: async () => Response.json({ status: "waking" }, { status: 503 }),
  });
  assert.equal(expired, false);
  assert.deepEqual(states, ["checking", "waking", "timed-out"]);
});

test("the read-only hosted preview verifies the actual Qdrant backend", async () => {
  const request = new Request("https://preview.example/api/readiness");
  const env = { VERCEL_ENV: "preview", VERCEL: "1", CAREER_HUB_API_ORIGIN: "https://upstream.example" };
  for (const [backend, status] of [["chroma", 503], ["qdrant", 200]] as const) {
    const inspect = fakeHealth({ ...healthy, vector: { status: "ok", backend } });
    const result = await handleApi(request, ["readiness"], env, (url, init) => {
      assert.equal(new URL(String(url)).origin, env.CAREER_HUB_API_ORIGIN);
      assert.equal(new Headers(init?.headers).has(previewTokenHeader), false);
      return inspect(url, init);
    });
    assert.equal(result.status, status);
  }
});

test("writable preview probes the isolated gateway with the server token", async () => {
  const request = new Request("https://preview.example/api/readiness", {
    headers: { [previewTokenHeader]: "untrusted" },
  });
  const env = {
    VERCEL_ENV: "preview", VERCEL: "1",
    CAREER_HUB_API_ORIGIN: "https://production-api.example",
    CAREER_HUB_PREVIEW_API_ORIGIN: "https://staging-api.example",
    CAREER_HUB_PREVIEW_API_TOKEN: "f".repeat(64),
  };
  const inspect = fakeHealth(healthy);
  const result = await handleApi(request, ["readiness"], env, (url, init) => {
    assert.equal(new URL(String(url)).origin, env.CAREER_HUB_PREVIEW_API_ORIGIN);
    assert.equal(new Headers(init?.headers).get(previewTokenHeader), env.CAREER_HUB_PREVIEW_API_TOKEN);
    return inspect(url, init);
  });
  assert.deepEqual(await result.json(), { status: "ready", semantic: "ok" });
  assert.equal(result.headers.has(previewTokenHeader), false);
});
