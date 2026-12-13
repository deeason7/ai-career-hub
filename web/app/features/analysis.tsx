"use client";

import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { ApiError, api } from "../../lib/client";
import { jsonPost, waitForTask, workflowError } from "../../lib/applicant-workflow";
import type { DraftInputs, ResumeOption, TaskAccepted } from "../../lib/applicant-workflow";

type Ats = {
  score: number;
  semantic_score: number;
  keyword_score: number;
  structure_score: number;
  matched_keywords?: string[];
  missing_keywords?: string[];
  recommendations?: string[];
  breakdown?: { semantic_weight?: number };
};

type LearningRecommendation = string | { skill?: string; resource?: string; platform?: string; timeline?: string };

type Findings = {
  ats?: Ats;
  skill_gap?: { priority_gaps?: string[]; learning_recommendations?: LearningRecommendation[] } | null;
  interview_questions?: string[] | null;
};

type AgentReport = {
  status: string;
  summary: { company?: string; role?: string; ats_score?: number };
  full_results: Pick<Findings, "skill_gap" | "interview_questions"> & {
    ats_result?: Ats;
    job_description?: string;
    company_research?: string;
    cover_letter?: { cover_letter: string };
  };
  errors: string[];
  application?: { cover_letter_id: string; application_id: string };
  save_error?: string;
};

type Result = { kind: "match"; draft: DraftInputs; report: Findings } | { kind: "agent"; report: AgentReport };

export default function Analysis({ onExpired, onOpenLetter, onDraft, resumeRevision = 0 }: {
  onExpired: () => void;
  onOpenLetter: (id: string) => void;
  onDraft: (draft: DraftInputs) => void;
  resumeRevision?: number;
}) {
  const [resumes, setResumes] = useState<ResumeOption[]>();
  const [resumeId, setResumeId] = useState("");
  const [mode, setMode] = useState<"match" | "agent">("match");
  const [error, setError] = useState("");
  const [loadingError, setLoadingError] = useState("");
  const [reload, setReload] = useState(0);
  const [result, setResult] = useState<Result>();
  const [busy, setBusy] = useState(false);
  const requestKeys = useRef(new Map<string, string>());
  const pending = useRef<AbortController | null>(null);

  useEffect(() => () => pending.current?.abort(), []);
  useEffect(() => {
    const controller = new AbortController();
    void api<ResumeOption[]>("resumes", { signal: controller.signal }).then((records) => {
      if (controller.signal.aborted) return;
      setLoadingError("");
      setResumes(records);
      setResumeId((previous) => records.some((record) => record.id === previous)
        ? previous : (records.find((record) => record.is_active) ?? records[0])?.id ?? "");
    }).catch((err) => {
      if (!controller.signal.aborted) setLoadingError(workflowError(err, onExpired));
    });
    return () => controller.abort();
  }, [reload, onExpired, resumeRevision]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!resumeId || pending.current) return;
    const data = new FormData(event.currentTarget);
    const input = String(data.get("posting") ?? "").trim();
    if (!input) return;
    const controller = new AbortController();
    const signal = controller.signal;
    pending.current = controller;
    setBusy(true);
    setError("");
    setResult(undefined);
    const key = JSON.stringify([resumeId, input]);
    try {
      if (mode === "match") {
        const response = await api<Findings | TaskAccepted>("analysis/job-match", jsonPost({ resume_id: resumeId, job_description: input }, signal));
        const report = "task_id" in response ? await waitForTask<Findings>("analysis/task/" + response.task_id, signal) : response;
        if (!signal.aborted) setResult({ kind: "match", draft: { resumeId, posting: input }, report });
      } else {
        const requestId = requestKeys.current.get(key) ?? crypto.randomUUID();
        requestKeys.current.set(key, requestId);
        const response = await api<AgentReport | TaskAccepted>("agent/analyze", jsonPost({
          resume_id: resumeId, job_url: input, save_application: true, request_id: requestId,
        }, signal));
        const report = "task_id" in response ? await waitForTask<AgentReport>("agent/task/" + response.task_id, signal) : response;
        if (!signal.aborted) setResult({ kind: "agent", report });
      }
    } catch (err) {
      if (signal.aborted) return;
      if (mode === "agent" && err instanceof ApiError && err.status === 409) {
        requestKeys.current.delete(key);
        setError("The prior saved application is unavailable. Submit again to start a new run.");
      } else setError(workflowError(err, onExpired));
    } finally {
      pending.current = null;
      if (!signal.aborted) setBusy(false);
    }
  }

  return <section className="feature-stack" aria-labelledby="analysis-heading">
    <h1 id="analysis-heading">Job analysis</h1>
    <form className="panel form" onSubmit={submit}>
      <div className="feature-actions" aria-label="Analysis mode">
        <button className="secondary" type="button" aria-pressed={mode === "match"} onClick={() => setMode("match")} disabled={busy}>Job Match</button>
        <button className="secondary" type="button" aria-pressed={mode === "agent"} onClick={() => setMode("agent")} disabled={busy}>Quick Apply</button>
      </div>
      <label>Résumé <select required value={resumeId} onChange={(event) => setResumeId(event.target.value)} disabled={busy || !resumes?.length}>
        {!resumeId && <option value="">Select a résumé</option>}
        {resumes?.map((record) => <option key={record.id} value={record.id}>{record.name} — {record.original_filename}{record.is_active ? " (active)" : ""}</option>)}
      </select></label>
      {loadingError && <div role="alert" className="error">{loadingError} <button type="button" className="secondary" onClick={() => setReload((value) => value + 1)}>Retry</button></div>}
      {resumes?.length === 0 && <p>Upload a résumé to start analysis.</p>}
      {mode === "match" ? <label>Job description <textarea name="posting" key="posting" required rows={7} maxLength={10_000} disabled={busy} /></label>
        : <label>Job posting URL <input name="posting" key="url" type="url" required maxLength={500} placeholder="https://example.com/jobs/…" disabled={busy} /></label>}
      {error && <p role="alert" className="error">{error}</p>}
      <button className="primary" disabled={busy || !resumeId || Boolean(loadingError)}>{busy ? "Analyzing…" : mode === "match" ? "Analyze job match" : "Analyze and save draft"}</button>
    </form>
    {busy && <p role="status">Analysis is running. You can use the other workspace tabs while it finishes.</p>}
    {result?.kind === "match" && <div className="panel feature-stack">
      <h2>Match results</h2><Report findings={result.report} />
      <button className="primary" onClick={() => onDraft(result.draft)}>Draft a cover letter</button>
    </div>}
    {result?.kind === "agent" && <AgentResults result={result.report} onOpenLetter={onOpenLetter} />}
  </section>;
}

function Terms({ label, items }: { label: string; items?: string[] | null }) {
  if (!items?.length) return null;
  return <div><h3>{label}</h3><ul>{items.map((term, index) => <li key={index}>{term}</li>)}</ul></div>;
}

function Report({ findings }: { findings: Findings }) {
  const ats = findings.ats;
  const learning = findings.skill_gap?.learning_recommendations?.map((recommendation) =>
    typeof recommendation === "string" ? recommendation
      : [recommendation.skill, recommendation.resource, recommendation.platform, recommendation.timeline].filter(Boolean).join(" · "),
  ).filter(Boolean);
  return <>
    {ats && <div>
      <h3>Fit score · {ats.score}/100</h3>
      {ats.breakdown?.semantic_weight === 0 && <p>Semantic scoring was unavailable. The fit score uses keyword and résumé structure only.</p>}
      <p>Semantic {ats.semantic_score} · Keyword {ats.keyword_score} · Structure {ats.structure_score}</p>
      <div className="feature-grid"><Terms label="Matched keywords" items={ats.matched_keywords} /><Terms label="Missing keywords" items={ats.missing_keywords} /></div>
      <Terms label="Suggestions" items={ats.recommendations} />
    </div>}
    <Terms label="Priority skill gaps" items={findings.skill_gap?.priority_gaps} />
    <Terms label="Learning recommendations" items={learning} />
    <Terms label="Interview questions" items={findings.interview_questions} />
  </>;
}

function AgentResults({ result, onOpenLetter }: { result: AgentReport; onOpenLetter: (id: string) => void }) {
  const detail = result.full_results;
  const savedLetterId = result.application?.cover_letter_id;
  return <div className="panel feature-stack">
    <h2>{[result.summary.role, result.summary.company].filter(Boolean).join(" · ") || "Quick Apply results"}</h2>
    {result.status === "partial" && <p role="status">Some analysis steps could not finish.</p>}
    {result.status === "failed" && <p role="alert" className="error">The analysis did not finish.</p>}
    {result.save_error && <p role="alert" className="error">{result.save_error}</p>}
    {savedLetterId && <div><p>The draft and wishlist entry are saved.</p><button className="primary" onClick={() => onOpenLetter(savedLetterId)}>Open saved cover letter</button></div>}
    {!detail.ats_result && typeof result.summary.ats_score === "number" && <p>Fit score at analysis · {result.summary.ats_score}/100</p>}
    <Report findings={{ ats: detail.ats_result, skill_gap: detail.skill_gap, interview_questions: detail.interview_questions }} />
    <Terms label="Analysis notices" items={result.errors} />
    {detail.company_research && <details><summary>Company research</summary><p className="workflow-text">{detail.company_research}</p></details>}
    {detail.job_description && <details><summary>Posting text read from the URL</summary><p className="workflow-text">{detail.job_description}</p></details>}
    {!savedLetterId && detail.cover_letter?.cover_letter && <details open><summary>Unsaved draft</summary><p className="workflow-text">{detail.cover_letter.cover_letter}</p></details>}
  </div>;
}
