export class ApiError extends Error {
  public status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

let refreshing: Promise<boolean> | undefined;

async function sessionIsActive() {
  const session = await send("session/me");
  if (session.status === 401) return false;
  if (!session.ok) throw await toError(session);
  return true;
}

async function refreshSession() {
  if (!refreshing) {
    const refresh = async () => {
      // A different tab can finish refreshing while this tab waits for the lock.
      if (await sessionIsActive()) return true;
      const response = await send("session/refresh", { method: "POST" });
      if (response.status === 401) {
        const payload = await response.json().catch(() => undefined);
        return payload?.error === "refresh_revoked" && await sessionIsActive();
      }
      if (!response.ok) throw await toError(response);
      return true;
    };
    refreshing = (
      typeof navigator !== "undefined" && navigator.locks
        ? navigator.locks.request("careerhub-session-refresh", refresh)
        : refresh()
    ).finally(() => { refreshing = undefined; });
  }
  return refreshing;
}

async function toError(response: Response): Promise<ApiError> {
  const payload = await response.json().catch(() => undefined);
  const fallback = response.status === 413
    ? "The file exceeds the upload limit for this deployment. Choose a smaller file."
    : "Career Hub is temporarily unavailable.";
  return new ApiError(response.status, payload?.message ?? fallback);
}

async function send(path: string, init?: RequestInit) {
  try {
    return await fetch("/api/" + path, { ...init, cache: "no-store" });
  } catch {
    throw new ApiError(503, "The connection was interrupted. Check your connection and try again.");
  }
}

export async function apiResponse(path: string, init?: RequestInit, allowRefresh = true): Promise<Response> {
  let response = await send(path, init);
  if (response.status === 401 && allowRefresh && await refreshSession()) {
    response = await send(path, init);
  }
  if (!response.ok) throw await toError(response);
  return response;
}

export async function api<T>(path: string, init?: RequestInit, allowRefresh = true): Promise<T> {
  const response = await apiResponse(path, init, allowRefresh);
  if (response.status === 204) return undefined as T;
  return response.json();
}
