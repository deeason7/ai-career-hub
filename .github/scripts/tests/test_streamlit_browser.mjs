import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { launchChromium, probeBrowser } from "../streamlit_browser.mjs";

const origin = "https://careerhub.test";
const landing = '<main data-testid="stMain"><h1>AI Career Hub</h1><button>Login</button></main>';
let browser;

before(async () => {
  browser = await launchChromium();
});

after(async () => {
  if (browser) await browser.close();
});

function fixtureBrowser(pages, requests = []) {
  return {
    async newContext(options) {
      const context = await browser.newContext(options);
      await context.route("**/*", async (route) => {
        const url = new URL(route.request().url());
        assert.equal(url.origin, origin);
        requests.push(url.pathname);
        await route.fulfill({
          contentType: "text/html; charset=utf-8",
          body: pages[url.pathname] ?? "",
        });
      });
      return context;
    },
  };
}

test("a sleeping hosting page fails without activating its wake button", async () => {
  const requests = [];
  const fixture = fixtureBrowser({
    "/": '<form action="/wake"><button>Yes, get this app back up!</button></form>',
  }, requests);
  const result = await probeBrowser(fixture, origin, { timeoutMs: 3_000 });
  assert.equal(result.status, "asleep");
  assert.equal(result.httpStatus, 200);
  assert.equal(result.controlsMs, undefined);
  assert.equal(result.socket, "not-observed");
  assert.ok(!requests.includes("/wake"));
});

test("app startup failure is distinct from a sleeping host", async () => {
  const fixture = fixtureBrowser({
    "/": '<iframe src="/app"></iframe>',
    "/app": `${landing}<div data-testid="stException">ImportError</div>`,
  });
  const result = await probeBrowser(fixture, origin, { timeoutMs: 3_000 });
  assert.equal(result.status, "startup-error");
});

test("the landing-only check works before activation; strict mode requires the CTA", async () => {
  const fixture = fixtureBrowser({ "/": landing });
  assert.equal((await probeBrowser(fixture, origin, { timeoutMs: 3_000 })).status, "landing-ready");
  assert.equal((await probeBrowser(fixture, origin, { timeoutMs: 3_000, requireDemo: true })).status, "demo-entry-missing");
});

test("the public path uses the sample match in an app iframe instead of the model", async () => {
  const requests = [];
  const fixture = fixtureBrowser({
    "/": '<iframe src="/app"></iframe>',
    "/app": `${landing}<form class="st-key-landing-hero" action="/demo"><button>Request demo</button></form><form action="/footer"><button>Request demo</button></form>`,
    "/demo": '<pre>Maya Calder</pre><form action="/analyze"><button>Analyze résumé</button></form><form action="/match"><button>Run Job Match</button></form>',
    "/match": "<h2>Job Match Results</h2>",
  }, requests);
  const result = await probeBrowser(fixture, origin, { timeoutMs: 5_000, requireDemo: true });
  assert.equal(result.status, "demo-ready");
  assert.ok(result.controlsMs >= 0 && result.controlsMs <= result.elapsedMs);
  assert.ok(requests.includes("/demo"));
  assert.ok(!requests.includes("/footer"));
  assert.ok(requests.includes("/match"));
  assert.ok(!requests.includes("/analyze"));
});

test("saved results keep the demo usable but fail live verification", async () => {
  const fixture = fixtureBrowser({
    "/": `${landing}<form class="st-key-landing-hero" action="/demo"><button>Request demo</button></form>`,
    "/demo": '<pre>Maya Calder</pre><button>Analyze résumé</button><form action="/match"><button>Run Job Match</button></form>',
    "/match": "<h2>Saved Job Match Results</h2>",
  });
  assert.equal(
    (await probeBrowser(fixture, origin, { timeoutMs: 5_000, requireDemo: true })).status,
    "demo-match-saved",
  );
});
