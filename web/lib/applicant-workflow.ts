import { ApiError, api } from "./client.ts";

export type ResumeOption = { id: string; name: string; original_filename: string; is_active: boolean };
export type DraftInputs = { resumeId: string; posting: string };

export type Task<T> = {
  status: "PENDING" | "STARTED" | "SUCCESS" | "FAILURE";
  result?: T | null;
  error?: string | null;
};

export type TaskAccepted = { task_id: string };

export function jsonPost(body: unknown, signal?: AbortSignal): RequestInit {
  return { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body), signal };
}

export function workflowError(error: unknown, onExpired: () => void) {
  if (error instanceof ApiError && error.status === 401) {
    onExpired();
    return "";
  }
  return error instanceof Error ? error.message : "The request could not be completed. Try again.";
}

export function pause(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) { reject(signal.reason); return; }
    const stop = () => { clearTimeout(timer); reject(signal.reason); };
    const timer = setTimeout(() => {
      signal.removeEventListener("abort", stop);
      resolve();
    }, ms);
    signal.addEventListener("abort", stop, { once: true });
  });
}

export async function waitForTask<T>(path: string, signal: AbortSignal): Promise<T> {
  const deadline = Date.now() + 180_000;
  while (Date.now() < deadline) {
    await pause(2_000, signal);
    try {
      const task = await api<Task<T>>(path, { signal: AbortSignal.any([signal, AbortSignal.timeout(Math.max(1, deadline - Date.now()))]) });
      if (task.status === "FAILURE") throw new Error(task.error || "The task failed. Try again.");
      if (task.status === "SUCCESS") {
        if (task.result == null) throw new Error("The API returned an empty task result.");
        return task.result;
      }
    } catch (error) {
      if (signal.aborted) throw signal.reason;
      if (!(error instanceof ApiError) || ![429, 503].includes(error.status)) throw error;
    }
  }
  throw new Error("The task is taking longer than expected. Check saved records before trying again.");
}
