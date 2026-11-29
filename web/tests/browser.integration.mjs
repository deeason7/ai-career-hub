import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import test from "node:test";
import { chromium } from "playwright-core";

// This test creates accounts. Keep both destinations on the disposable local stack.
const apiOrigin = "http://127.0.0.1:8000";
const webOrigin = "http://127.0.0.1:3000";

async function newAccount() {
  const email = `web-${randomUUID()}@example.com`;
  const password = randomUUID() + "Aa1!";
  const response = await fetch(apiOrigin + "/api/v1/auth/register", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ email, password, full_name: "Browser Test" }),
  });
  assert.equal(response.status, 201, "Disposable account registration");
  return { email, password };
}

async function signIn(page, account) {
  await page.goto(webOrigin);
  await page.getByLabel("Email").fill(account.email);
  await page.getByLabel("Password").fill(account.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByRole("heading", { name: "Job tracker" }).waitFor();
}

test("two accounts use the real API through the web proxy", { timeout: 180_000 }, async () => {
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    const context = await browser.newContext();
    const page = await context.newPage();
    const check = await context.request.get(webOrigin + "/api/readiness");
    assert.equal(check.status(), 200, "Web proxy reports dependency readiness");
    assert.deepEqual(await check.json(), { status: "ready", semantic: "ok" });
    const owner = await newAccount();
    await signIn(page, owner);
    await page.getByRole("button", { name: "Add application" }).click();
    await page.getByLabel("Company").fill("Browser Test Company");
    await page.getByLabel("Role", { exact: true }).fill("Test Engineer");
    await page.getByRole("button", { name: "Save application" }).click();
    await page.getByRole("heading", { name: "Test Engineer" }).waitFor();

    const cookies = await context.cookies();
    assert.ok(cookies.some(c => c.name === "careerhub_access" && c.httpOnly && c.path === "/api"));
    assert.ok(cookies.some(c => c.name === "careerhub_refresh" && c.httpOnly && c.path === "/api/session"));
    await context.clearCookies({ name: "careerhub_access" });
    const refreshed = page.waitForResponse(r => r.url() === webOrigin + "/api/session/refresh" && r.status() === 200);
    await page.reload();
    await refreshed;
    await page.getByRole("heading", { name: "Test Engineer" }).waitFor();

    const otherContext = await browser.newContext();
    const other = await otherContext.newPage();
    await signIn(other, await newAccount());
    await other.getByText("No applications yet.", { exact: true }).waitFor();
    await otherContext.close();

    await page.getByRole("button", { name: "Edit Test Engineer" }).click();
    await page.getByLabel("Role", { exact: true }).fill("Senior Test Engineer");
    await page.getByRole("button", { name: "Save application" }).click();
    await page.getByRole("heading", { name: "Senior Test Engineer" }).waitFor();
    page.once("dialog", dialog => dialog.accept());
    await page.getByRole("button", { name: "Delete Senior Test Engineer" }).click();
    await page.getByText("No applications yet.", { exact: true }).waitFor();

    await page.getByRole("button", { name: "Sign out" }).click();
    await page.getByRole("button", { name: "Sign in", exact: true }).waitFor();
    assert.ok(!(await context.cookies()).some(c => c.name.startsWith("careerhub_")));
    assert.equal((await context.request.get(webOrigin + "/api/session/me")).status(), 401);
  } finally {
    await browser.close();
  }
});
