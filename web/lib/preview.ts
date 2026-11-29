type Environment = Readonly<Record<string, string | undefined>>;

export function readinessOnlyPreview(env: Environment) {
  if (env.VERCEL_ENV !== "preview") return false;
  if (!env.CAREER_HUB_PREVIEW_API_ORIGIN) return true;
  try {
    const isolated = new URL(env.CAREER_HUB_PREVIEW_API_ORIGIN);
    return isolated.protocol !== "https:"
      || isolated.origin === "https://deeason-careerhub.hf.space"
      || Boolean(env.CAREER_HUB_API_ORIGIN && isolated.origin === new URL(env.CAREER_HUB_API_ORIGIN).origin);
  } catch {
    return true;
  }
}
