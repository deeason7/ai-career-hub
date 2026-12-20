import { strict as assert } from "node:assert";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { launchChromium } from "./streamlit_browser.mjs";

const app = "http://127.0.0.1:8501";
const api = "http://127.0.0.1:8000/api/v1";
const email = `streamlit-ci-${randomUUID()}@example.com`;
const password = `Fixture-only_${randomUUID()}`;
const user = { email, password, full_name: "Maya Calder" };
const resume = Buffer.from(`Maya Calder

SUMMARY
Software engineer building Python web services.

SKILLS
Python, FastAPI, PostgreSQL, Docker

EXPERIENCE
Software Engineering Intern, Juniper Atlas Studio
- Built an internal FastAPI service backed by PostgreSQL.
- Added automated tests and Docker builds for API changes.

EDUCATION
B.S. Information Science
`);
const posting = `Backend Engineer — Northwind Labs

Build and test Python web services using FastAPI, Docker and PostgreSQL.
We also maintain production Redis queues and support database migrations.`;

const registration = await fetch(`${api}/auth/register`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(user),
});
assert.equal(registration.status, 201, "disposable account registration");

const browser = await launchChromium();
let step = "sign in";
let page;
try {
  const freshPage = async () => {
    const session = await browser.newPage({
      acceptDownloads: true,
      viewport: { width: 1280, height: 900 },
    });
    session.setDefaultTimeout(25_000);
    await session.goto(app);
    return session;
  };
  page = await freshPage();
  const button = (name) => page.getByRole("button", { name }).first();
  const nav = (name) => page.getByTestId("stSidebar").getByRole("link", { name });
  const login = async () => {
    const form = page.getByTestId("stForm").filter({
      has: page.getByRole("button", { name: "Login", exact: true }),
    });
    await form.getByRole("textbox", { name: "Email", exact: true }).fill(email);
    await form.getByLabel("Password", { exact: true }).fill(password);
    await form.getByRole("button", { name: "Login", exact: true }).click();
    await button(/I Understand/).click();
    const title = page.getByTestId("stMain").locator("h1");
    const home = title.filter({ hasText: /Home$/ });
    const tracker = title.filter({ hasText: /Tracker$/ });
    await home.or(tracker).first().waitFor();
    // After accepting the terms, a new Home session opens its tour dialog on
    // the next render. Wait for its dismiss button before using the sidebar.
    if (await home.isVisible()) await button(/^Maybe later$/).click();
    await nav(/Resumes/).waitFor();
    return tracker.isVisible();
  };

  await login();
  step = "upload and analyze a résumé";
  await nav(/Resumes/).click();
  await page.getByRole("textbox", { name: /Resume Label/ }).fill("Browser fixture résumé");
  await page.locator('input[type="file"]').setInputFiles({
    name: "sample-resume.txt", mimeType: "text/plain", buffer: resume,
  });
  await page.getByText("sample-resume.txt", { exact: true }).waitFor();
  await button(/Upload & Parse/).click();
  const resumeCard = page.getByTestId("stExpander").filter({
    has: page.locator("summary").filter({ hasText: "Browser fixture résumé" }),
  });
  await resumeCard.locator("summary").click();
  await resumeCard.getByRole("button", { name: /View Analysis/ }).click();
  await resumeCard.getByText(/Built an internal FastAPI service backed by PostgreSQL/).first().waitFor();

  step = "score and hand off the same posting";
  await nav(/Job Match/).click();
  const description = page.getByRole("textbox", { name: "Job Description" });
  await description.fill(posting);
  await description.press("Tab");
  await button(/Analyze/).click();
  await button(/Write a cover letter for this JD/).click({ timeout: 45_000 });

  step = "verify indexing and generate a reviewed draft";
  await page.getByText(/RAG Context/).click();
  const indexed = page.getByText("Indexed résumé chunks", { exact: true }).first();
  const rebuild = button("Rebuild résumé index");
  await indexed.or(rebuild).first().waitFor();
  if (!(await indexed.isVisible())) await rebuild.click();
  await indexed.waitFor();
  await button(/Generate Cover Letter/).click();
  const active = page.getByRole("textbox", { name: "Active cover letter (read-only)" });
  await active.waitFor({ timeout: 45_000 });
  await page.getByText(/Honesty 9\/10/).first().waitFor();

  step = "refine, activate and download a PDF";
  const command = page.getByRole("textbox", { name: "Or describe your own change" });
  await command.fill("Make this shorter.");
  await command.press("Tab");
  await button(/Apply Refinement/).click();
  await page.getByText(/v1.*Make this shorter.*\d{4}-\d{2}-\d{2}/).first().click({ timeout: 45_000 });
  await button(/Activate this version/).click();
  await page.waitForFunction(() => [...document.querySelectorAll("textarea")].some(
    (input) => !input.closest('[data-testid="stExpander"]') && input.value.startsWith("Revised fixture"),
  ));
  assert.match(await active.inputValue(), /^Revised fixture/);
  await button(/Download PDF/).click();
  const [pdf] = await Promise.all([page.waitForEvent("download"), button(/Save PDF/).click()]);
  assert.equal((await readFile(await pdf.path())).subarray(0, 5).toString(), "%PDF-");

  step = "persist tracker status and details across sign-out and sign-in";
  await nav(/Tracker/).click();
  await page.getByText(/Northwind Labs.*Backend Engineer.*wishlist/i).first().click();
  await button(/Advance.*Applied/).click();
  const applicationCard = (name) => page.getByTestId("stExpander").filter({
    has: page.locator("summary").filter({ hasText: name }),
  });
  const originalCard = applicationCard(/Northwind Labs.*Backend Engineer.*applied/i);
  const editForm = (card) => card.getByTestId("stForm").filter({
    has: page.getByRole("button", { name: "Save details", exact: true }),
  });
  const openDetails = async (card) => {
    const summary = card.locator("summary");
    await summary.waitFor();
    const form = editForm(card);
    if (!(await form.isVisible())) await summary.click();
    await form.waitFor();
    return form;
  };
  const form = await openDetails(originalCard);
  await form.getByRole("textbox", { name: "Company", exact: true }).fill("Northwind Research");
  await form.getByRole("textbox", { name: "Role / Title", exact: true }).fill("Platform Engineer");
  const notes = "Confirm the interview date with the hiring team.";
  await form.getByRole("textbox", { name: "Notes", exact: true }).fill(notes);
  await form.getByRole("button", { name: "Save details", exact: true }).click();
  const savedTitle = /Northwind Research.*Platform Engineer.*applied/i;
  await applicationCard(savedTitle).locator("summary").waitFor();

  step = "verify saved Tracker fields in a fresh browser context";
  await button(/Logout/).click();
  await page.getByRole("button", { name: "Login", exact: true }).waitFor();
  // A new context cannot retain form values or a previous Tracker render.
  await page.close();
  page = await freshPage();
  const onTracker = await login();
  if (!onTracker) await nav(/Tracker/).click();
  const savedCard = applicationCard(savedTitle);
  const savedForm = await openDetails(savedCard);
  assert.equal(await savedCard.count(), 1);
  assert.equal(await savedForm.getByRole("textbox", { name: "Company", exact: true }).inputValue(), "Northwind Research");
  assert.equal(await savedForm.getByRole("textbox", { name: "Role / Title", exact: true }).inputValue(), "Platform Engineer");
  assert.equal(await savedForm.getByRole("textbox", { name: "Notes", exact: true }).inputValue(), notes);
  console.log("Signed-in browser workflow passed: upload, match, QA, revision, PDF and tracker.");
} catch (error) {
  console.error(`Signed-in browser workflow failed at: ${step}`);
  if (page) {
    const errors = page.getByTestId("stException").or(page.getByTestId("stAlert"));
    for (const message of await errors.allTextContents().catch(() => [])) {
      console.error(message.slice(0, 500));
    }
  }
  throw error;
} finally {
  await browser.close();
}
