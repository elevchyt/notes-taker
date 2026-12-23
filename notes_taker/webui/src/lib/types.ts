// Shared types mirroring the FastAPI backend contract.

export interface HealthResponse {
  ok: boolean
  version: string
}

export interface AppStateData {
  running: boolean
  session: string | null
  sources: string[]
  elapsed: number
  busy: string | null
}

export interface SessionListItem {
  name: string
  title: string
  started_at: string | null
  /** Recording length in seconds, or null if unknown. */
  duration: number | null
  chunks: number
  summarized: boolean
}

export interface SessionsPage {
  items: SessionListItem[]
  total: number
  offset: number
  limit: number
  has_more: boolean
}

export interface SessionDetail {
  name: string
  meta: Record<string, unknown>
  transcript: string
  summary: string
  has_audio: boolean
}

export interface ShareResponse {
  ok: boolean
  url?: string
  raw_url?: string
  key?: string
  error?: string
}

export interface AppConfig {
  language: string
  whisper_model: string
  summarizer: {
    backend: string
    local_model: string
    extra_instructions: string
  }
  audio: {
    capture_mic: boolean
    capture_system: boolean
    chunk_seconds: number
  }
  storage: {
    keep_audio: boolean
  }
  sharing: {
    pastebin_api_key: string
  }
  auto_summarize_on_stop: boolean
  start_on_login: boolean
  [key: string]: unknown
}

export interface SetupStatus {
  whisper_exe: string | null
  llama_server_exe: string | null
  llama_cli_exe: string | null
  whisper_models: string[]
  llm_models: string[]
  ready: boolean
  llm_ready: boolean
}

export interface WhisperModelInfo {
  key: string
  size_mb: number
  multilingual: boolean
  downloaded: boolean
}

export interface LlmModelInfo {
  key: string
  size_mb: number
  desc: string
  downloaded: boolean
}

export interface ModelsResponse {
  whisper: WhisperModelInfo[]
  llm: LlmModelInfo[]
  default_whisper: string
  default_llm: string
}

// ---- WebSocket events -----------------------------------------------------

export interface WsStateEvent {
  type: "state"
  running: boolean
  session: string | null
  sources: string[]
  elapsed: number
  busy: string | null
}

export interface WsTranscriptEvent {
  type: "transcript"
  text: string
  ts: string
}

export interface WsProgressEvent {
  type: "progress"
  task: string // "setup" | "model:<key>"
  pct: number // 0..100 or -1
  read: number
  total: number
  done?: boolean
  error?: string | null
}

export interface WsLogEvent {
  type: "log"
  level: string
  msg: string
}

export interface WsSetupEvent extends SetupStatus {
  type: "setup"
}

export interface WsSessionsChangedEvent {
  type: "sessions_changed"
}

export interface WsModelsChangedEvent {
  type: "models_changed"
}

export interface WsOpenSessionEvent {
  type: "open_session"
  name: string
}

/** Replaces the live transcript, for a page that missed some of it (Android). */
export interface WsTranscriptSyncEvent {
  type: "transcript_sync"
  lines: { text: string; ts: string }[]
}

/** The Android app's own updater. */
export interface UpdateState {
  phase:
    | "idle"
    | "checking"
    | "none"
    | "available"
    | "downloading"
    | "ready"
    | "error"
  current: string
  version: string | null
  percent: number
  error: string | null
}

export interface WsUpdateEvent extends UpdateState {
  type: "update"
}

export type WsEvent =
  | WsTranscriptSyncEvent
  | WsUpdateEvent
  | WsStateEvent
  | WsTranscriptEvent
  | WsProgressEvent
  | WsLogEvent
  | WsSetupEvent
  | WsSessionsChangedEvent
  | WsModelsChangedEvent
  | WsOpenSessionEvent

export interface LogLine {
  level: string
  msg: string
  ts: number
}
