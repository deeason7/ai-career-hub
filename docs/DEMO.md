# Try Career Hub with a fictional candidate

[Project home](../README.md) · [Open the app](https://deeason-career.streamlit.app) · [Current status](PROJECT_STATUS.md)

## Open the guest demo

1. Open the app and select **Request demo** beside **Sign in**. The app starts
   with a fictional résumé and sample job postings.
2. Select **Analyze résumé** to see its skills and experience. Pick a posting
   and choose **Run Job Match** to see the score and skills covered. Try the
   other posting to compare the evidence and gaps.
3. Generate a cover letter, review any flagged claims, or generate a tailored
   résumé that prioritizes the sample's existing experience. The guest demo
   labels saved examples when live services are unavailable.
4. Choose **Add to tracker**, then change the sample application stage and
   choose **Save status**. Switch postings to add another card. Guest tracker
   changes stay in the current demo session.

When editing fictional fixtures or their scoring, run
`PYTHONPATH=backend python .github/scripts/generate_demo_reference.py --write`
from the repository root to refresh the bundled sample. CI checks it against
the same fixture and keyword and structure scoring used by the backend.

## Explore the saved workspace

Sign in to walk through saved drafts, revisions, and persistent tracker entries
with the fictional documents below.

### Get the sample material

| File | Use |
|---|---|
| [Download the sample résumé](https://raw.githubusercontent.com/deeason7/ai-career-hub/main/backend/evals/datasets/resumes/backend_python.txt) | Save as `backend_python.txt`, then upload it in Resumes. |
| [Open the sample job posting](https://raw.githubusercontent.com/deeason7/ai-career-hub/main/backend/evals/datasets/jobs/python_backend.txt) | Copy the text into Job Match and Cover Letter. |

These are repository evaluation fixtures, not a real person's career or an open
vacancy. Their companies, accomplishments, and metrics are fictional. Use them
only to explore the app; do not copy their claims into your own application.

### Walk through one application

1. **Open the [Streamlit app](https://deeason-career.streamlit.app) and register.**
   If you see a sleep page, use its wake control and wait for the workspace.
   The password needs at least 12 characters, a digit, and an uppercase character
   or symbol. The limit is 72 UTF-8 bytes. Some characters use more than one byte.
2. **Go to Resumes and upload `backend_python.txt`.** Give it a label, choose
   **Upload & Parse**, and inspect **View Analysis**. Use **Set as Active** if needed
   so this résumé is selected for the workflow. The app accepts PDF, DOCX, or TXT
   up to 5 MiB; document parsing can be imperfect.
3. **Open Job Match and paste the sample posting.** Review the score components,
   skill gaps, and interview questions. Look for the résumé's Python, FastAPI,
   PostgreSQL, and Redis experience; investigate any gaps against the source text.
   There is no required score for this walkthrough. A score is not a hiring verdict.
4. **Open Cover Letter and generate a saved draft for the same pair.** Read the
   AI review and compare every factual claim with the sample résumé. Request a
   focused refinement, for example:

   > Emphasize the FastAPI billing service and PostgreSQL migration work. Keep
   > the tone direct, and do not add experience or achievements absent from the résumé.

5. **Review and activate the revision, then export a PDF.** In Version History,
   choose **Activate this version** after the refinement finishes. Under Your
   Cover Letter, choose **Download PDF**, then **Save PDF**. Export uses the active
   letter, so check its text before downloading. If generation or refinement fails,
   inspect the saved result before resubmitting; an API restart can interrupt work.
6. **Open Tracker and confirm the application entry.** Saved-letter generation
   attempts to create a wishlist item. Check its company and role, set an optional
   deadline, and save changes. If no item was created, use **Add New Application**;
   this form also accepts notes. In v4.6.0, existing entries support status and
   deadline updates. Mark it applied only after submitting through the employer's
   process. The unreleased Tracker adds **Save details** for company, role, and
   notes. [Unreleased changes](../CHANGELOG.md#unreleased)

You should finish with fit feedback, a reviewed draft and PDF, and a tracker
record you can return to. Model output varies; finishing the checklist matters
more than matching a particular score or generated sentence.

## Explore Quick Apply separately

A public job URL starts research, analysis, a draft, and interview preparation.
Some job sites block fetching. Paste the posting into Job Match and Cover
Letter if that happens. The unreleased import fix handles public postings
with descriptions stored only in structured JSON-LD.
[Unreleased changes](../CHANGELOG.md#unreleased)

Select a résumé, enter a public job URL, and choose **Analyze and save draft**.
Check the posting the app read and
review any partial results. When the draft is saved, choose **Open saved cover
letter** to review its claims, request a refinement, and export a PDF. Tracker
holds a linked wishlist entry with the source URL. QA feedback may be unavailable,
so check the saved text against the résumé. If saving fails, you can download the
generated draft as TXT and retry with the same URL and résumé in the session.
Open Cover Letter or Tracker after a reload to find saved work. [Release evidence](PROJECT_STATUS.md)

## If something interrupts the demo

| What you see | What to do |
|---|---|
| Streamlit sleep screen | Use the page's wake control; wait for the application itself to load. |
| API waking or temporary service error | Wait for recovery and retry the read. For a write, check saved records before submitting again. |
| Model/provider busy | Allow the current request to finish or report failure. Repeated submissions can create more work. |
| Unexpected extraction or draft | Compare it with the source, correct the input, and review before export. |
| `{"status":"ready","semantic":"legacy-unverified"}` | You opened a diagnostic endpoint. It does not show the product or prove semantic inference; return to the Streamlit app. |

The [status page](PROJECT_STATUS.md) separates live checks from older workflow
evidence. Free hosting can sleep or hit provider limits; availability is not guaranteed.

## After exploring

Use only fictional data for this walkthrough. You can delete the sample résumé
and tracker item, but the current app does not provide complete erasure of all
derived vectors or an account-deletion route. See [data handling](../SECURITY.md#data-handling)
before deciding whether to upload personal documents.
