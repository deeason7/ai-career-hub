import { appendFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { pathToFileURL } from "node:url";
import { parseArgs } from "node:util";

const login = (frame) => frame.getByTestId("stMain").getByRole("button", { name: /^(Login|Sign in)$/i });
const demo = (frame) => frame.locator(".st-key-landing-hero")
  .getByRole("button", { name: "Request demo", exact: true });
const sample = (frame) => frame.getByRole("button", { name: "Analyze résumé", exact: true });
const match = (frame) => frame.getByRole("button", { name: "Run Job Match", exact: true });
const results = (frame) => frame.getByRole("heading", { name: "Job Match Results", exact: true });
const savedResults = (frame) => frame.getByRole("heading", { name: "Saved Job Match Results", exact: true });

const problems = [
  ["asleep", (frame) => frame.getByText(/get this app back up|app has gone to sleep/i)],
  ["startup-error", (frame) => frame.getByText(/This app has encountered an error|Error running your app/i)],
  ["startup-error", (frame) => frame.locator('[data-testid="stException"]')],
];

export function launchChromium() {
  const root = process.env.CAREER_HUB_BROWSER_ROOT;
  const manifest = root ? join(root, "package.json") : new URL("../../web/package.json", import.meta.url);
  const { chromium } = createRequire(manifest)("playwright-core");
  return chromium.launch({ channel: "chrome", timeout: 60_000 });
}

async function waitForView(page, expected, timeoutMs) {
  const deadline = performance.now() + timeoutMs;
  do {
    // Community Cloud may embed the app in an iframe. Include its host page for
    // the wake prompt and its app frame for the Streamlit controls.
    for (const [status, find] of [...problems, ...expected]) {
      for (const frame of page.frames()) {
        const locator = find(frame).first();
        if (await locator.isVisible().catch(() => false)) {
          return { status, frame, locator };
        }
      }
    }
    await delay(150);
  } while (performance.now() < deadline);
  return {};
}

export function observeTransport(page, origin) {
  // A browser-level socket event alone does not prove the app sent any data.
  const state = { socket: "not-observed" };
  page.on("websocket", (socket) => {
    const target = new URL(socket.url());
    if (!["ws:", "wss:"].includes(target.protocol)) return;
    target.protocol = target.protocol === "wss:" ? "https:" : "http:";
    if (target.origin !== origin || !target.pathname.endsWith("/_stcore/stream")) return;
    if (state.socket === "not-observed") state.socket = "opened";
    socket.once("framereceived", () => { state.socket = "received"; });
    socket.once("socketerror", () => {
      if (state.socket !== "received") state.socket = "error";
    });
  });
  return state;
}

export async function probeBrowser(browser, url, {
  requireDemo = false,
  mobile = false,
  timeoutMs = 45_000,
} = {}) {
  const start = performance.now();
  const remaining = () => Math.max(1, Math.ceil(start + timeoutMs - performance.now()));
  const origin = new URL(url).origin;
  let transport, controlsMs, httpStatus, redirected = false;
  const result = (status) => ({
    status: redirected ? "unexpected-origin" : status,
    elapsedMs: Math.round(performance.now() - start),
    controlsMs, httpStatus, socket: transport?.socket ?? "not-observed",
  });
  const viewport = mobile ? { width: 390, height: 844 } : { width: 1280, height: 900 };
  const context = await browser.newContext({
    viewport,
    reducedMotion: "reduce",
  });
  let failure = "navigation-failed";
  try {
    const page = await context.newPage();
    page.on("framenavigated", (frame) => {
      if (frame === page.mainFrame() && /^https?:/.test(frame.url())) {
        redirected = new URL(frame.url()).origin !== origin;
      }
    });
    transport = observeTransport(page, origin);
    const response = await page.goto(url, { waitUntil: "domcontentloaded", timeout: remaining() });
    httpStatus = response?.status();
    if (!response?.ok()) {
      return result("navigation-failed");
    }
    if (redirected) return result("unexpected-origin");
    const landing = await waitForView(page, [["login", login]], remaining());
    if (landing.status !== "login") {
      return result(landing.status ?? "landing-missing");
    }

    failure = "landing-unusable";
    await landing.frame.getByRole("heading", { name: /AI Career Hub/ }).first().waitFor({ timeout: remaining() });
    const heroButton = demo(landing.frame);
    // Older builds only have one demo button. New builds scope the probe to its hero.
    const demoButton = await heroButton.isVisible() ? heroButton
      : landing.frame.getByRole("button", { name: "Request demo", exact: true }).first();
    if (!(await demoButton.isVisible())) {
      if (requireDemo) return result("demo-entry-missing");

      // Older releases show an introductory overlay before the sign-in form.
      const skip = landing.frame.getByText("✕ Skip to sign in", { exact: true });
      if (await skip.isVisible()) await skip.click({ timeout: remaining() });
      await login(landing.frame).click({ trial: true, timeout: remaining() });
      controlsMs = Math.round(performance.now() - start);
      return result("landing-ready");
    }

    if (redirected) return result("unexpected-origin");
    failure = "demo-entry-failed";
    const entryBox = await demoButton.boundingBox({ timeout: remaining() });
    if (!entryBox || entryBox.y < 0 || entryBox.y + entryBox.height > viewport.height) {
      return result("demo-entry-outside-first-screen");
    }
    await demoButton.click({ trial: true, timeout: remaining() });
    controlsMs = Math.round(performance.now() - start);
    await demoButton.click({ timeout: remaining() });
    const guest = await waitForView(page, [["guest", sample]], remaining());
    if (guest.status !== "guest") {
      return result(guest.status ?? "demo-entry-failed");
    }
    if (await results(guest.frame).isVisible()) {
      return result("demo-session-not-fresh");
    }
    await guest.frame.getByText(/\bMaya Calder\b/).first().waitFor({ timeout: remaining() });
    // Scoring the bundled posting does not invoke generation or write account data.
    if (redirected) return result("unexpected-origin");
    failure = "demo-match-failed";
    await match(guest.frame).click({ timeout: remaining() });
    const scored = await waitForView(
      page, [["demo-ready", results], ["demo-match-saved", savedResults]], remaining(),
    );
    return result(scored.status ?? "demo-match-failed");
  } catch {
    // Browser errors can include redirects and cookies. Report only fixed labels.
    return result(failure);
  } finally {
    await context.close();
  }
}

function ready({ status }) {
  return status === "demo-ready" || status === "landing-ready";
}

function report(label, check) {
  const line = `${label}: ${check.status} (${check.elapsedMs} ms)`
    + ` controls_ms=${check.controlsMs ?? "unknown"} http=${check.httpStatus ?? "unknown"} socket=${check.socket}`;
  console.log(line);
  if (process.env.GITHUB_STEP_SUMMARY) {
    appendFileSync(process.env.GITHUB_STEP_SUMMARY, `- ${line}\n`);
  }
}

async function main() {
  const { values } = parseArgs({
    options: {
      url: { type: "string" },
      "require-demo": { type: "boolean" },
      "allow-recovery": { type: "boolean" },
      mobile: { type: "boolean" },
    },
  });
  let url;
  try {
    url = new URL(values.url);
  } catch {
    throw new Error("Provide a valid --url");
  }
  if (url.username || url.password || url.search || url.hash || !["http:", "https:"].includes(url.protocol)) {
    throw new Error("Use an HTTP(S) app URL without credentials, query parameters, or a fragment");
  }

  const browser = await launchChromium();
  try {
    const options = { requireDemo: values["require-demo"] };
    const first = await probeBrowser(browser, url.href, options);
    report("First browser visit", first);
    if (!ready(first)) {
      process.exitCode = 1;
      if (first.status === "asleep") return;
      await delay(5_000);
      const retry = await probeBrowser(browser, url.href, options);
      report("Recovery visit", retry);
      if (!(values["allow-recovery"] && ready(retry))) return;
      process.exitCode = 0;
    }
    if (values.mobile) {
      const mobile = await probeBrowser(browser, url.href, { ...options, mobile: true });
      report("Fresh mobile session", mobile);
      if (!ready(mobile)) process.exitCode = 1;
    }
  } finally {
    await browser.close();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch(() => {
    console.error("Streamlit browser probe could not start. Check Chrome, Playwright and probe options.");
    process.exitCode = 1;
  });
}
