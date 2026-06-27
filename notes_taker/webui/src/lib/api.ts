// Same-origin REST client for the NotesTaker FastAPI backend.
import type {
  AppConfig,
  AppStateData,
  HealthResponse,
  ModelsResponse,
  SessionDetail,
  SessionsPage,
  SetupStatus,
  ShareResponse,
} from "./types"

export class ApiError extends Error {
  status: number
  body: unknown
  constructor(status: number, message: string, body?: unknown) {
    super(message)
    this.name = "ApiError"
    this.status = status
    this.body = body
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  })
  let body: unknown = null
  const text = await res.text()
  if (text) {
    try {
      body = JSON.parse(text)
    } catch {
      body = text
    }
  }
  if (!res.ok) {
    const errMsg =
      (body && typeof body === "object" && "error" in body
        ? String((body as { error: unknown }).error)
        : undefined) || res.statusText || `HTTP ${res.status}`
    throw new ApiError(res.status, errMsg, body)
  }
  return body as T
}

export const api = {
  health: () => request<HealthResponse>("/api/health"),
  state: () => request<AppStateData>("/api/state"),

  startRecording: (title?: string) =>
    request<{ ok: boolean; session?: string; error?: string }>(
      "/api/recording/start",
      { method: "POST", body: JSON.stringify(title ? { title } : {}) },
    ),
  stopRecording: () =>
    request<{ ok: boolean; session?: string | null; discarded?: boolean }>(
      "/api/recording/stop",
      { method: "POST" },
    ),

  /** One page of sessions (newest first). `limit<=0` returns all. */
  sessions: (offset = 0, limit = 0) =>
    request<SessionsPage>(
      `/api/sessions?offset=${offset}&limit=${limit}`,
    ),
  session: (name: string) =>
    request<SessionDetail>(`/api/sessions/${encodeURIComponent(name)}`),
  summarize: (name: string, backend?: string) =>
    request<{ ok: boolean; error?: string | null }>(
      `/api/sessions/${encodeURIComponent(name)}/summarize`,
      { method: "POST", body: JSON.stringify(backend ? { backend } : {}) },
    ),
  /** URL for the session's combined recording (served with Range support). */
  audioUrl: (name: string) =>
    `/api/sessions/${encodeURIComponent(name)}/audio`,
  shareSession: (name: string) =>
    request<ShareResponse>(`/api/sessions/${encodeURIComponent(name)}/share`, {
      method: "POST",
    }),

  config: () => request<AppConfig>("/api/config"),
  patchConfig: (updates: Record<string, unknown>) =>
    request<AppConfig>("/api/config", {
      method: "PATCH",
      body: JSON.stringify(updates),
    }),

  setupStatus: () => request<SetupStatus>("/api/setup/status"),
  models: () => request<ModelsResponse>("/api/models"),
  downloadModel: (key: string) =>
    request<{ ok: boolean; error?: string | null }>("/api/models/download", {
      method: "POST",
      body: JSON.stringify({ key }),
    }),
  installSetup: (skipLlm = false) =>
    request<{ ok: boolean; error?: string | null }>("/api/setup/install", {
      method: "POST",
      body: JSON.stringify({ skip_llm: skipLlm }),
    }),

  openFolder: (which: "sessions" | "install" | "session", name?: string) =>
    request<{ ok: boolean; error?: string }>("/api/open-folder", {
      method: "POST",
      body: JSON.stringify({ which, ...(name ? { name } : {}) }),
    }),
  /** Open an http(s) URL in the system browser (the app runs in a Chrome
   *  --app window, so links must be handed to the OS opener). */
  openExternal: (url: string) =>
    request<{ ok: boolean; error?: string }>("/api/open-external", {
      method: "POST",
      body: JSON.stringify({ url }),
    }),
}
