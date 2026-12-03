type Environment = Readonly<Record<string, string | undefined>>;

export function httpOrigin(value: string | undefined, hosted: boolean): string | undefined {
  if (!value) return;
  try {
    const url = new URL(value);
    const loopback = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
    const supported = url.protocol === "https:" || (!hosted && loopback && url.protocol === "http:");
    if (supported && !url.hostname.endsWith(".") && url.pathname === "/"
      && !url.search && !url.hash && !url.username && !url.password) {
      return url.origin;
    }
  } catch {
    return;
  }
}

export const previewTokenHeader = "x-career-hub-preview-token";

export function isolatedPreview(env: Environment) {
  if (env.VERCEL_ENV !== "preview") return;
  const origin = httpOrigin(env.CAREER_HUB_PREVIEW_API_ORIGIN, true);
  const production = httpOrigin(env.CAREER_HUB_API_ORIGIN, true);
  const token = env.CAREER_HUB_PREVIEW_API_TOKEN;
  if (production && origin && origin !== production && origin !== "https://deeason-careerhub.hf.space"
    && token && /^[a-f0-9]{64}$/.test(token)) {
    return { origin, token };
  }
}

export function readinessOnlyPreview(env: Environment) {
  return env.VERCEL_ENV === "preview" && !isolatedPreview(env);
}
