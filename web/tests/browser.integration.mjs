import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import test from "node:test";
import { chromium } from "playwright-core";

// This test creates accounts and documents on the disposable local stack.
const webOrigin = "http://127.0.0.1:3000";

async function newAccount(page) {
  const email = `web-${randomUUID()}@example.com`;
  const password = randomUUID() + "Aa1!";
  await page.goto(webOrigin);
  await page.getByRole("button", { name: "Create an account", exact: true }).click();
  await page.getByLabel("Name", { exact: true }).fill("Browser Test");
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  const registration = page.waitForResponse(r => r.url() === webOrigin + "/api/session/register");
  await page.getByRole("button", { name: "Create account", exact: true }).click();
  assert.equal((await registration).status(), 201, "Disposable account registration through the web proxy");
  await page.getByText("Account created. Sign in to continue.", { exact: true }).waitFor();
  assert.equal(await page.getByLabel("Email", { exact: true }).inputValue(), email);
  return { email, password };
}

async function signIn(page, account) {
  await page.getByLabel("Email").fill(account.email);
  await page.getByLabel("Password").fill(account.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByRole("heading", { name: "Job tracker" }).waitFor();
}

const resumeText = "Résumé of Jordan Reyes.\nBuilt a Python data pipeline and maintained PostgreSQL services.";

async function uploadResume(page, name) {
  await page.getByLabel("Résumé name").fill(name);
  await page.getByLabel("Résumé file").setInputFiles({
    name: "resume.txt",
    mimeType: "text/plain",
    buffer: Buffer.from(resumeText),
  });
  const uploaded = page.waitForResponse(r => r.url() === webOrigin + "/api/resumes/upload");
  await page.getByRole("button", { name: "Upload résumé", exact: true }).click();
  const response = await uploaded;
  assert.equal(response.status(), 201, "Upload a synthetic UTF-8 résumé through the web proxy");
  await page.getByRole("heading", { name, exact: true }).waitFor();
  return response.json();
}

async function activateResume(page, resume) {
  const changed = page.waitForResponse(r => r.url() === `${webOrigin}/api/resumes/${resume.id}/activate`);
  await page.getByRole("button", { name: "Activate " + resume.name, exact: true }).click();
  assert.equal((await changed).status(), 200, "Activate a résumé through the web proxy");
  const row = page.getByRole("listitem").filter({ has: page.getByRole("heading", { name: resume.name, exact: true }) });
  await row.getByText("Active", { exact: true }).waitFor();
}

async function exerciseDraftWorkflow(page, resume) {
  const posting = "Data Engineer\nBuild Python pipelines, maintain PostgreSQL, and deploy to Kubernetes.";
  const match = { ats: { score: 82, semantic_score: 80, keyword_score: 84, structure_score: 90 },
    skill_gap: { priority_gaps: ["Kubernetes"], learning_recommendations: [{ skill: "Kubernetes", resource: "Kubernetes Basics" }] },
    interview_questions: ["How would you check a failed pipeline?"] };
  const taskId = randomUUID();
  const letter = { id: randomUUID(), task_id: taskId, job_description: posting,
    generated_text: "I build reliable Python pipelines.", created_at: new Date().toISOString(), status: "success" };
  const saved = { ...letter, id: randomUUID(), job_description: "Platform Engineer", generated_text: "I maintain PostgreSQL services." };
  const revision = { id: randomUUID(), version_number: 1, created_at: letter.created_at,
    generated_text: "I maintain reliable data pipelines.", user_command: "Shorten the opening" };
  const matchCalls = [];
  const generationCalls = [];
  const refinementCalls = [];
  let activated = false;
  const pattern = /\/api\/(?:analysis|agent|cover-letters)(?:\/|\?|$)/;
  await page.route(pattern, async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.slice("/api/".length);
    const send = (json, status = 200) => route.fulfill({ json, status });
    switch (path) {
      case "analysis/job-match":
        matchCalls.push(request.postDataJSON());
        return send({ task_id: taskId, status: "PENDING" }, 202);
      case `analysis/task/${taskId}`: return send({ status: "SUCCESS", result: match });
      case "cover-letters/generate":
        generationCalls.push(request.postDataJSON());
        return send({ ...letter, generated_text: null, status: "pending" }, 202);
      case `cover-letters/task/${taskId}`: return send({ status: "SUCCESS", result: letter.generated_text });
      case "cover-letters": return send(generationCalls.length ? [letter, saved] : []);
      case `cover-letters/${letter.id}`: return send(activated ? { ...letter, generated_text: revision.generated_text } : letter);
      case `cover-letters/${letter.id}/refine`:
        refinementCalls.push(request.postDataJSON());
        return send({ ...revision, generated_text: "" }, 202);
      case `cover-letters/${letter.id}/revisions`: return send(refinementCalls.length ? [revision] : []);
      case `cover-letters/${letter.id}/revisions/1/activate`:
        activated = true;
        return send({ ...letter, generated_text: revision.generated_text });
      case `cover-letters/${letter.id}/pdf`:
        return route.fulfill({ contentType: "application/pdf", body: "%PDF-1.4\n%%EOF\n" });
      case "agent/analyze": return send({ status: "saved", summary: { role: "Platform Engineer" }, full_results: {}, errors: [],
        application: { cover_letter_id: saved.id, application_id: randomUUID() } });
      case `cover-letters/${saved.id}`: return send(saved);
      case `cover-letters/${saved.id}/revisions`: return send([]);
      default: return route.abort();
    }
  });
  try {
    // Keep provider-dependent responses deterministic while testing browser state and selections.
    const analysis = page.getByRole("button", { name: "Job Match & Quick Apply", exact: true });
    await analysis.click();
    await page.getByLabel("Job description").fill(posting);
    await page.getByRole("button", { name: "Analyze job match" }).click();
    await page.getByText("Kubernetes · Kubernetes Basics", { exact: true }).waitFor();
    assert.deepEqual(matchCalls, [{ resume_id: resume.id, job_description: posting }]);
    await page.getByRole("button", { name: "Draft a cover letter" }).click();
    const letters = page.getByRole("region", { name: "Cover letters", exact: true });
    assert.equal(await letters.getByLabel("Job description").inputValue(), posting);
    await page.getByRole("button", { name: "Generate cover letter" }).click();
    await page.getByText("Draft ready for review.", { exact: true }).waitFor();
    assert.deepEqual(generationCalls, matchCalls);
    await page.getByLabel("Refinement instruction").fill(revision.user_command);
    await page.getByRole("button", { name: "Request refinement" }).click();
    await page.getByText("Version 1 · Shorten the opening", { exact: true }).click();
    await page.getByRole("button", { name: "Activate this version" }).click();
    await page.getByText("Version 1 is active.", { exact: true }).waitFor();
    assert.equal(refinementCalls[0].command, revision.user_command);
    assert.match(refinementCalls[0].request_id, /^[\da-f-]{36}$/);
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "Download PDF" }).click();
    assert.equal((await download).suggestedFilename(), "cover-letter.pdf");

    const openSaved = page.getByRole("button", { name: "Open saved cover letter" });
    await analysis.click();
    await page.getByRole("button", { name: "Quick Apply", exact: true }).click();
    await page.getByLabel("Job posting URL").fill("https://example.com/jobs/platform-engineer");
    await page.getByRole("button", { name: "Analyze and save draft" }).click();
    await openSaved.click();
    await page.getByText(saved.generated_text, { exact: true }).waitFor();
    await page.getByRole("button", { name: "Data Engineer", exact: true }).click();
    await page.getByText(revision.generated_text, { exact: true }).filter({ visible: true }).waitFor();
    await analysis.click();
    await openSaved.click();
    await page.getByText(saved.generated_text, { exact: true }).waitFor();
  } finally {
    await page.unroute(pattern);
  }
}

test("two accounts use the real API through the web proxy", { timeout: 180_000 }, async () => {
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    const context = await browser.newContext();
    const page = await context.newPage();
    const check = await context.request.get(webOrigin + "/api/readiness");
    assert.equal(check.status(), 200, "Web proxy reports dependency readiness");
    assert.deepEqual(await check.json(), { status: "ready", semantic: "ok" });
    const owner = await newAccount(page);
    await signIn(page, owner);
    await page.getByRole("button", { name: "Résumés", exact: true }).click();
    await page.getByText("No résumés yet.", { exact: true }).waitFor();
    const resume = await uploadResume(page, "Python résumé");
    assert.equal(resume.is_active, true, "The first résumé is active");
    const alternate = await uploadResume(page, "Alternate résumé");
    await activateResume(page, alternate);
    await activateResume(page, resume);
    await page.getByRole("button", { name: "View Python résumé", exact: true }).click();
    await page.getByRole("region", { name: "Résumé preview for Python résumé" }).getByText("Built a Python data pipeline", { exact: false }).waitFor();
    await page.getByRole("button", { name: "Close preview", exact: true }).click();
    const deleted = page.waitForResponse(r => r.url() === `${webOrigin}/api/resumes/${alternate.id}` && r.request().method() === "DELETE");
    page.once("dialog", dialog => dialog.accept());
    await page.getByRole("button", { name: "Delete Alternate résumé", exact: true }).click();
    assert.equal((await deleted).status(), 204, "Delete a résumé through the web proxy");
    await page.getByText("Résumé deleted.", { exact: true }).waitFor();
    await page.getByRole("heading", { name: "Python résumé", exact: true }).waitFor();
    await page.getByRole("heading", { name: "Alternate résumé", exact: true }).waitFor({ state: "detached" });
    await exerciseDraftWorkflow(page, resume);
    await page.getByRole("button", { name: "Tracker", exact: true }).click();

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
    await signIn(other, await newAccount(other));
    await other.getByText("No applications yet.", { exact: true }).waitFor();
    await other.getByRole("button", { name: "Résumés", exact: true }).click();
    await other.getByText("No résumés yet.", { exact: true }).waitFor();
    assert.equal((await otherContext.request.get(`${webOrigin}/api/resumes/${resume.id}`)).status(), 404, "Another account cannot view that résumé");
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
