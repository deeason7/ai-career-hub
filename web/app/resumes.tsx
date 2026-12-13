"use client";

import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { ApiError, api } from "../lib/client";

const MAX_FILE_SIZE = 5 * 1024 * 1024;
const MAX_RESUMES = 10;

interface Resume {
  id: string;
  name: string;
  original_filename: string;
  is_active: boolean;
  is_permanent: boolean;
  expires_at: string | null;
}

type Preview = { id: string; name: string } & (
  { state: "loading" } | { state: "ready"; text: string } | { state: "failed"; message: string }
);

function resumeError(error: unknown) {
  if (error instanceof ApiError && error.status === 413) return "This file is too large for the upload. Try a smaller file.";
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}

export default function Resumes({ onExpired, onChanged }: { onExpired: () => void; onChanged: () => void }) {
  const [resumes, setResumes] = useState<Resume[]>();
  const [revision, setRevision] = useState(0);
  const [listError, setListError] = useState("");
  const [actionError, setActionError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<Preview>();
  const mutation = useRef<AbortController | null>(null);
  const previewRequest = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void api<Resume[]>("resumes", { signal: controller.signal }).then((items) => {
      if (!controller.signal.aborted) setResumes(items);
    }).catch((error) => {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && error.status === 401) onExpired();
      else setListError(resumeError(error));
    });
    return () => controller.abort();
  }, [onExpired, revision]);

  useEffect(() => () => {
    mutation.current?.abort();
    previewRequest.current?.abort();
  }, []);

  function reload() {
    setListError("");
    setResumes(undefined);
    setRevision((previous) => previous + 1);
  }

  async function change(path: string, init: RequestInit, message: string, after?: () => void) {
    if (mutation.current) return;
    const controller = new AbortController();
    mutation.current = controller;
    setBusy(true);
    setActionError("");
    setNotice("");
    try {
      await api(path, { ...init, signal: controller.signal });
      if (controller.signal.aborted) return;
      after?.();
      reload();
      onChanged();
      setNotice(message);
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && error.status === 401) onExpired();
      else if (error instanceof ApiError && error.status === 503) {
        setActionError("We couldn't confirm that change. Review the refreshed list before trying again.");
        reload();
        onChanged();
      } else setActionError(resumeError(error));
    } finally {
      mutation.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    const name = String(values.get("name")).trim();
    const file = values.get("file");
    setNotice("");
    if (!name || !(file instanceof File) || file.size === 0) {
      setActionError("Enter a résumé name and choose a file.");
      return;
    }
    if (file.size > MAX_FILE_SIZE) {
      setActionError("Choose a file under 5 MiB.");
      return;
    }
    values.set("name", name);
    void change("resumes/upload", { method: "POST", body: values }, "Résumé uploaded.", () => form.reset());
  }

  async function openPreview(resume: Resume) {
    previewRequest.current?.abort();
    const controller = new AbortController();
    previewRequest.current = controller;
    const details = { id: resume.id, name: resume.name };
    setPreview({ ...details, state: "loading" });
    try {
      const result = await api<{ raw_text: string }>("resumes/" + resume.id, { signal: controller.signal });
      if (!controller.signal.aborted) setPreview({ ...details, state: "ready", text: result.raw_text });
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && error.status === 401) onExpired();
      else setPreview({ ...details, state: "failed", message: resumeError(error) });
    } finally {
      if (previewRequest.current === controller) previewRequest.current = null;
    }
  }

  function closePreview() {
    previewRequest.current?.abort();
    setPreview(undefined);
  }

  function remove(resume: Resume) {
    if (!window.confirm(`Delete “${resume.name}” and its saved cover letters?`)) return;
    void change("resumes/" + resume.id, { method: "DELETE" }, "Résumé deleted.", () => {
      if (preview?.id === resume.id) closePreview();
    });
  }

  const writesDisabled = busy || !resumes;
  const full = (resumes?.length ?? 0) >= MAX_RESUMES;

  return (
    <section aria-labelledby="resumes-title">
      <div className="section-header"><h1 id="resumes-title">Résumés</h1></div>
      <form className="panel editor" onSubmit={upload}>
        <h2>Upload a résumé</h2>
        <div className="fields">
          <label>Résumé name <input name="name" maxLength={100} required disabled={writesDisabled || full} /></label>
          <label>Résumé file <input name="file" type="file" accept=".pdf,.docx,.txt" aria-describedby="resume-formats" required disabled={writesDisabled || full} /></label>
        </div>
        <p id="resume-formats">PDF, DOCX, or TXT. Keep files under 4 MB for hosted uploads.</p>
        {full && <p>Delete a résumé before uploading another. Each account can store up to 10.</p>}
        {actionError && <p className="error" role="alert">{actionError}</p>}
        {notice && <p role="status">{notice}</p>}
        <div className="actions"><button className="primary" disabled={writesDisabled || full}>{busy ? "Please wait…" : "Upload résumé"}</button></div>
      </form>

      <div className="panel tracker-list">
        <div className="list-header"><h2>Saved résumés</h2></div>
        {listError ? <div className="list-empty" role="alert"><p>{listError}</p><button className="secondary" type="button" onClick={reload}>Try again</button></div>
          : resumes?.length ? (
            <ul className="job-list">
              {resumes.map((resume) => (
                <li className="job-row" key={resume.id}>
                  <div className="job-title"><h3>{resume.name}</h3><p>{resume.original_filename}</p></div>
                  {resume.is_active ? <span className="status-label">Active</span> : <span />}
                  <span className="deadline">{resume.is_permanent ? "No expiration" : resume.expires_at
                    ? <time dateTime={resume.expires_at}>Expires {resume.expires_at.slice(0, 10)}</time> : ""}</span>
                  <div className="row-actions">
                    <button type="button" onClick={() => void openPreview(resume)} aria-label={"View " + resume.name}>View</button>
                    {!resume.is_active && <button type="button" disabled={writesDisabled} onClick={() => void change("resumes/" + resume.id + "/activate", { method: "PUT" }, "Active résumé updated.")} aria-label={"Activate " + resume.name}>Activate</button>}
                    <button type="button" className="delete" disabled={writesDisabled} onClick={() => remove(resume)} aria-label={"Delete " + resume.name}>Delete</button>
                  </div>
                </li>
              ))}
            </ul>
          ) : <p className="list-empty" role="status">{resumes ? "No résumés yet." : "Loading résumés…"}</p>}
      </div>
      {preview && (
        <section className="panel resume-details" aria-label={"Résumé preview for " + preview.name}>
          <div className="section-header">
            <h2>{preview.name}</h2>
            <button className="secondary" type="button" onClick={closePreview}>Close preview</button>
          </div>
          {preview.state === "loading" && <p role="status">Loading résumé text…</p>}
          {preview.state === "ready" && <pre>{preview.text}</pre>}
          {preview.state === "failed" && <p role="alert" className="error">{preview.message}</p>}
        </section>
      )}
    </section>
  );
}
