// All API calls go through here.
export interface Language {
  id: string;
  version: string;
  image: string;
  ext: string;
}

export interface Job {
  id: string;
  language: string;
  status: string;
  exit_code: number | null;
  stdout: string | null;
  stderr: string | null;
  runtime_ms: number | null;
  created_at: string;
}

export async function getLanguages(): Promise<Language[]> {
  const r = await fetch("/api/v1/languages");
  if (!r.ok) throw new Error("failed to load languages");
  return r.json();
}

export async function submitJob(
  language: string,
  source: string,
): Promise<{ id: string }> {
  const r = await fetch("/api/v1/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ language, source }),
  });
  if (!r.ok) {
    const detail = await r.json().catch(() => ({}));
    throw new Error(detail.detail || "submit failed");
  }
  return r.json();
}

export async function getJob(id: string): Promise<Job> {
  const r = await fetch(`/api/v1/jobs/${id}`);
  if (!r.ok) throw new Error("failed to fetch job");
  return r.json();
}
