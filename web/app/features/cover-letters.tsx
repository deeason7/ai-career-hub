"use client";

import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { ApiError, api, apiResponse } from "../../lib/client";
import { jsonPost, pause, waitForTask, workflowError } from "../../lib/applicant-workflow";
import type { DraftInputs, ResumeOption, TaskAccepted } from "../../lib/applicant-workflow";

type Review = { qa_score_honesty?: number | null; qa_score_tone?: number | null; qa_flags?: string | null };
type Letter = Review & { id: string; job_description: string; generated_text: string | null; status: string; created_at: string };
type Revision = Review & { id: string; version_number: number; generated_text: string; user_command: string; created_at: string };

const PAGE_SIZE = 10;
const REFINEMENT_WAIT = 150_000;

function isRefining(revision: Revision) {
  const timestamp = /(?:Z|[+-]\d{2}:\d{2})$/.test(revision.created_at) ? revision.created_at : revision.created_at + "Z";
  return !revision.generated_text.trim() && Date.now() - Date.parse(timestamp) < REFINEMENT_WAIT;
}

function reviewFlags(value?: string | null): string[] {
  try {
    const decoded: unknown = value ? JSON.parse(value) : [];
    return Array.isArray(decoded) ? decoded.filter((flag): flag is string => typeof flag === "string") : [];
  } catch { return []; }
}

function ReviewSummary({ review }: { review: Review }) {
  const flags = reviewFlags(review.qa_flags);
  return <div>
    {review.qa_score_honesty == null ? <p>QA review unavailable. Check the claims against your résumé.</p>
      : <p>QA honesty {review.qa_score_honesty}/10{review.qa_score_tone != null && ` · Tone ${review.qa_score_tone}/10`}</p>}
    {flags.length > 0 && <ul>{flags.map((flag, index) => <li key={index}>{flag}</li>)}</ul>}
  </div>;
}

function saveFile(file: Blob, filename: string) {
  const url = URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1_000);
}

export default function CoverLetters({ onExpired, activeLetterId, openRequest, draft, resumeRevision = 0 }: {
  onExpired: () => void;
  activeLetterId?: string;
  openRequest?: number;
  draft?: DraftInputs;
  resumeRevision?: number;
}) {
  const [resumes, setResumes] = useState<ResumeOption[]>();
  const [resumeId, setResumeId] = useState(draft?.resumeId ?? "");
  const [resumeError, setResumeError] = useState("");
  const [posting, setPosting] = useState(draft?.posting ?? "");
  const [history, setHistory] = useState<Letter[]>();
  const [page, setPage] = useState(0);
  const [historyError, setHistoryError] = useState("");
  const [selected, setSelected] = useState(activeLetterId);
  const [letter, setLetter] = useState<Letter>();
  const [revisions, setRevisions] = useState<Revision[]>([]);
  const [detailError, setDetailError] = useState("");
  const [revisionError, setRevisionError] = useState("");
  const [baseVersion, setBaseVersion] = useState<number>();
  const [reload, setReload] = useState(0);
  const [busy, setBusy] = useState<string>();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const write = useRef<AbortController | null>(null);
  const refineIntent = useRef<{ input: string; id: string } | null>(null);
  const detail = letter?.id === selected ? letter : undefined;

  useEffect(() => () => write.current?.abort(), []);
  useEffect(() => { if (activeLetterId) setSelected(activeLetterId); }, [activeLetterId, openRequest]);
  useEffect(() => {
    if (draft) { setPosting(draft.posting); setResumeId(draft.resumeId); }
  }, [draft]);

  useEffect(() => {
    const controller = new AbortController();
    void api<ResumeOption[]>("resumes", { signal: controller.signal }).then((items) => {
      if (controller.signal.aborted) return;
      setResumes(items);
      setResumeError("");
      setResumeId((current) => current && (draft?.resumeId === current || items.some((item) => item.id === current))
        ? current : (items.find((item) => item.is_active) ?? items[0])?.id ?? "");
    }).catch((err) => {
      if (!controller.signal.aborted) setResumeError(workflowError(err, onExpired));
    });
    return () => controller.abort();
  }, [draft, onExpired, reload, resumeRevision]);

  useEffect(() => {
    const controller = new AbortController();
    const query = new URLSearchParams({ skip: String(page * PAGE_SIZE), limit: String(PAGE_SIZE + 1) });
    void api<Letter[]>("cover-letters?" + query, { signal: controller.signal }).then((items) => {
      if (controller.signal.aborted) return;
      if (page && items.length === 0) { setPage(page - 1); return; }
      setHistory(items);
      setHistoryError("");
    }).catch((err) => {
      if (!controller.signal.aborted) setHistoryError(workflowError(err, onExpired));
    });
    return () => controller.abort();
  }, [onExpired, page, reload, resumeRevision]);

  useEffect(() => {
    setDetailError("");
    setRevisionError("");
    setRevisions([]);
    setBaseVersion(undefined);
    if (!selected) return;
    const controller = new AbortController();
    const signal = controller.signal;
    const path = "cover-letters/" + selected;
    void api<Letter>(path, { signal }).then((result) => {
      if (!signal.aborted) setLetter(result);
    }).catch((err) => {
      if (!signal.aborted) setDetailError(workflowError(err, onExpired));
    });
    async function watchRevisions() {
      try {
        const deadline = Date.now() + REFINEMENT_WAIT;
        while (!signal.aborted) {
          const items = await api<Revision[]>(path + "/revisions", { signal });
          if (signal.aborted) return;
          setRevisions(items);
          if (Date.now() >= deadline || !items.some(isRefining)) return;
          await pause(3_000, signal);
        }
      } catch (err) {
        if (!signal.aborted) setRevisionError(workflowError(err, onExpired));
      }
    }
    void watchRevisions();
    return () => controller.abort();
  }, [onExpired, reload, resumeRevision, selected]);

  function refresh() { setReload((value) => value + 1); }

  async function runWrite(label: string, action: (signal: AbortSignal) => Promise<void>) {
    if (write.current) return;
    const controller = new AbortController();
    write.current = controller;
    setBusy(label);
    setError("");
    setNotice("");
    try { await action(controller.signal); }
    catch (err) {
      if (!controller.signal.aborted) setError(workflowError(err, onExpired));
    } finally {
      write.current = null;
      if (!controller.signal.aborted) setBusy(undefined);
    }
  }

  function generate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void runWrite("Generating draft…", async (signal) => {
      const created = await api<Letter & TaskAccepted>("cover-letters/generate", jsonPost({ resume_id: resumeId, job_description: posting.trim() }, signal));
      if (signal.aborted) return;
      setSelected(created.id);
      refresh();
      await waitForTask<string>("cover-letters/task/" + created.task_id, signal);
      if (!signal.aborted) { setNotice("Draft ready for review."); refresh(); }
    });
  }

  function refine(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected) return;
    const form = event.currentTarget;
    const command = String(new FormData(form).get("command") ?? "").trim();
    if (command.length < 3) { setError("Enter a refinement instruction of at least three characters."); return; }
    const input = JSON.stringify([selected, baseVersion, command]);
    const id = refineIntent.current?.input === input ? refineIntent.current.id : crypto.randomUUID();
    refineIntent.current = { input, id };
    void runWrite("Submitting refinement…", async (signal) => {
      try {
        await api<Revision>("cover-letters/" + selected + "/refine", jsonPost({ command, base_version: baseVersion, request_id: id }, signal));
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) refineIntent.current = null;
        throw err;
      }
      if (signal.aborted) return;
      refineIntent.current = null;
      form.reset();
      setNotice("Refinement queued. Check the versions below.");
      refresh();
    });
  }

  function activate(revision: Revision) {
    void runWrite("Activating revision…", async (signal) => {
      const active = await api<Letter>(`cover-letters/${selected}/revisions/${revision.version_number}/activate`, { method: "POST", signal });
      if (!signal.aborted) { setLetter(active); setNotice(`Version ${revision.version_number} is active.`); refresh(); }
    });
  }

  function downloadPdf() {
    void runWrite("Preparing PDF…", async (signal) => {
      const response = await apiResponse(`cover-letters/${selected}/pdf`, { signal });
      const file = await response.blob();
      if (!signal.aborted) saveFile(file, "cover-letter.pdf");
    });
  }

  const selectedResumeAvailable = Boolean(resumes?.some((item) => item.id === resumeId));
  const message = busy || notice;
  return <section className="feature-stack" aria-labelledby="letters-heading">
    <h1 id="letters-heading">Cover letters</h1>
    <form className="panel form" onSubmit={generate}>
      <h2>Generate a draft</h2>
      <label>Résumé <select required value={selectedResumeAvailable ? resumeId : ""} onChange={(event) => setResumeId(event.target.value)} disabled={Boolean(busy)}>
        {!selectedResumeAvailable && <option value="">Select a résumé</option>}
        {resumes?.map((item) => <option key={item.id} value={item.id}>{item.name} — {item.original_filename}{item.is_active ? " (active)" : ""}</option>)}
      </select></label>
      {resumeError && <div className="error" role="alert">{resumeError} <button type="button" className="secondary" onClick={refresh}>Retry</button></div>}
      {resumes?.length === 0 && <p>Upload a résumé to generate a draft.</p>}
      {draft && Boolean(resumes?.length) && !selectedResumeAvailable && <p>The résumé from the match is unavailable. Choose another résumé.</p>}
      <label>Job description <textarea required minLength={50} maxLength={10_000} rows={6} value={posting} onChange={(event) => setPosting(event.target.value)} disabled={Boolean(busy)} /></label>
      <button className="primary" disabled={Boolean(busy || resumeError) || !selectedResumeAvailable || posting.trim().length < 50}>Generate cover letter</button>
    </form>
    {message && <p role="status">{message}</p>}
    {error && <p className="error" role="alert">{error}</p>}

    {selected && <div className="panel feature-stack">
      <h2>Active draft</h2>
      {detailError ? <div className="error" role="alert">{detailError} <button className="secondary" onClick={refresh}>Retry draft</button></div>
        : !detail ? <p role="status">Loading draft…</p>
        : !detail.generated_text ? <p>{detail.status === "failure" ? "Generation failed." : "This letter has no completed draft yet."} <button className="secondary" onClick={refresh}>Refresh draft</button></p>
        : <>
          <ReviewSummary review={detail} />
          <p className="workflow-text">{detail.generated_text}</p>
          <div className="feature-actions">
            <button className="secondary" onClick={() => saveFile(new Blob([detail.generated_text ?? ""], { type: "text/plain" }), "cover-letter.txt")}>Download TXT</button>
            <button className="secondary" onClick={downloadPdf} disabled={Boolean(busy)}>Download PDF</button>
          </div>
          <form className="form" onSubmit={refine}>
            <h3>Refine {baseVersion ? `version ${baseVersion}` : "the active draft"}</h3>
            {baseVersion && <button type="button" className="secondary" onClick={() => setBaseVersion(undefined)}>Use active draft</button>}
            <label>Refinement instruction <input minLength={3} maxLength={1000} required name="command" disabled={Boolean(busy)} /></label>
            <button className="primary" disabled={Boolean(busy)}>Request refinement</button>
          </form>
          <h3>Version history</h3>
          {revisionError && <div className="error" role="alert">{revisionError} <button className="secondary" onClick={refresh}>Retry versions</button></div>}
          {!revisions.length && !revisionError && <p>No revisions to display.</p>}
          {revisions.map((revision) => <details key={revision.id}>
            <summary>Version {revision.version_number} · {revision.user_command}</summary>
            {revision.generated_text.trim() ? <>
              <ReviewSummary review={revision} /><p className="workflow-text">{revision.generated_text}</p>
              <div className="feature-actions">
                <button className="secondary" disabled={Boolean(busy)} onClick={() => setBaseVersion(revision.version_number)}>Refine this version</button>
                <button className="primary" disabled={Boolean(busy)} onClick={() => activate(revision)}>Activate this version</button>
              </div>
            </> : <p>{isRefining(revision) ? "Refinement in progress." : "The revision has no completed draft. Refresh to check again."}</p>}
          </details>)}
        </>}
    </div>}

    <div className="panel feature-stack">
      <h2>Saved cover letters</h2>
      {historyError ? <div className="error" role="alert">{historyError} <button className="secondary" onClick={refresh}>Retry saved letters</button></div>
        : !history ? <p role="status">Loading saved letters…</p>
        : history.length === 0 ? <p>No cover letters saved yet.</p>
        : <ul className="letter-list">{history.slice(0, PAGE_SIZE).map((item) => <li key={item.id}>
          <button className="secondary" aria-current={selected === item.id ? "true" : undefined} onClick={() => setSelected(item.id)}>{item.job_description.split("\n")[0].slice(0, 76) || "Cover letter"}</button>
          <small>{item.created_at.slice(0, 10)} · {item.status}</small>
        </li>)}</ul>}
      {(page > 0 || (history?.length ?? 0) > PAGE_SIZE) && <div className="feature-actions" aria-label="Saved letter pagination">
        <button className="secondary" disabled={page === 0} onClick={() => { setHistory(undefined); setPage(page - 1); }}>Previous</button>
        <span>Page {page + 1}</span>
        <button className="secondary" disabled={(history?.length ?? 0) <= PAGE_SIZE} onClick={() => { setHistory(undefined); setPage(page + 1); }}>Next</button>
      </div>}
    </div>
  </section>;
}
