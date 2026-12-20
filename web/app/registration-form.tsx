"use client";

import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { ApiError, api } from "../lib/client";

export default function RegistrationForm({ onCancel, onRegistered }: {
  onCancel: () => void;
  onRegistered: (email: string) => void;
}) {
  const request = useRef<AbortController | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => () => request.current?.abort(), []);

  async function register(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (request.current) return;
    const values = new FormData(event.currentTarget);
    const email = String(values.get("email")).trim();
    const fullName = String(values.get("full_name")).trim();
    const body = { email, full_name: fullName || null, password: String(values.get("password")) };
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setError("");
    try {
      await api("session/register", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(body),
        signal: controller.signal,
      }, false);
      if (!controller.signal.aborted) onRegistered(email);
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && error.status === 409) {
        setError("An account with this email already exists. Sign in to continue.");
      } else if (error instanceof ApiError && error.status === 503) {
        setError("We couldn't confirm your account was created. Try signing in before registering again.");
      } else {
        setError(error instanceof ApiError ? error.message : "Could not create your account. Try again.");
      }
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return (
    <form className="panel form" onSubmit={register}>
      <h2>Create an account</h2>
      <label>Name <input name="full_name" autoComplete="name" maxLength={255} /></label>
      <label>Email <input name="email" type="email" autoComplete="username" maxLength={255} required /></label>
      <label>Password <input name="password" type="password" autoComplete="new-password" minLength={12} aria-describedby="password-help" required /></label>
      <p id="password-help">Use at least 12 characters, including a digit and an uppercase letter or symbol. The limit is 72 UTF-8 bytes. Some characters use more than one byte.</p>
      {error && <p role="alert" className="error">{error}</p>}
      <button className="primary" disabled={busy}>{busy ? "Creating account…" : "Create account"}</button>
      <button className="secondary" type="button" onClick={onCancel} disabled={busy}>Back to sign in</button>
    </form>
  );
}
