import { useCallback, useEffect, useRef, useState } from "react"
import { toast } from "sonner"

import { api } from "@/lib/api"
import { useWebSocket, type WsStatus } from "@/hooks/useWebSocket"
import type {
  AppStateData,
  LogLine,
  SetupStatus,
  UpdateState,
  WsEvent,
  WsProgressEvent,
} from "@/lib/types"

export interface ProgressState {
  task: string
  pct: number
  read: number
  total: number
  done?: boolean
  error?: string | null
}

const EMPTY_STATE: AppStateData = {
  running: false,
  session: null,
  sources: [],
  elapsed: 0,
  busy: null,
}

const EMPTY_SETUP: SetupStatus = {
  whisper_exe: null,
  llama_server_exe: null,
  llama_cli_exe: null,
  whisper_models: [],
  llm_models: [],
  ready: false,
  llm_ready: false,
}

export interface AppStore {
  wsStatus: WsStatus
  state: AppStateData
  setup: SetupStatus
  /** Live transcript lines for the current recording (cleared on stop). */
  transcript: { text: string; ts: string }[]
  /** Active progress tasks keyed by task name. */
  progress: Record<string, ProgressState>
  logs: LogLine[]
  /** The Android app's updater; null on the desktop. */
  update: UpdateState | null
  /** Bumps whenever the backend says sessions changed. */
  sessionsVersion: number
  /** Bumps whenever models/setup changed. */
  modelsVersion: number
  /** Set when an `open_session` event arrives; consumers clear it. */
  openSessionRequest: string | null
  clearOpenSessionRequest: () => void
  refreshSetup: () => Promise<void>
  refreshState: () => Promise<void>
}

const MAX_LOGS = 30

export function useAppStore(): AppStore {
  const [state, setState] = useState<AppStateData>(EMPTY_STATE)
  const [setup, setSetup] = useState<SetupStatus>(EMPTY_SETUP)
  const [transcript, setTranscript] = useState<{ text: string; ts: string }[]>(
    [],
  )
  const [progress, setProgress] = useState<Record<string, ProgressState>>({})
  const [logs, setLogs] = useState<LogLine[]>([])
  const [update, setUpdate] = useState<UpdateState | null>(null)
  const [sessionsVersion, setSessionsVersion] = useState(0)
  const [modelsVersion, setModelsVersion] = useState(0)
  const [openSessionRequest, setOpenSessionRequest] = useState<string | null>(
    null,
  )
  const wasRunning = useRef(false)

  const onEvent = useCallback((ev: WsEvent) => {
    switch (ev.type) {
      case "state": {
        const next: AppStateData = {
          running: ev.running,
          session: ev.session,
          sources: ev.sources,
          elapsed: ev.elapsed,
          busy: ev.busy,
        }
        // Clear transcript when a recording stops (ready for next session).
        if (wasRunning.current && !ev.running) {
          setTranscript([])
        }
        wasRunning.current = ev.running
        setState(next)
        break
      }
      case "transcript":
        setTranscript((prev) => [...prev, { text: ev.text, ts: ev.ts }])
        break
      case "transcript_sync":
        setTranscript(ev.lines)
        break
      case "update":
        setUpdate(ev)
        break
      case "progress": {
        const p = ev as WsProgressEvent
        setProgress((prev) => {
          const next = { ...prev, [p.task]: { ...p } }
          // Remove finished/non-erroring tasks shortly after completion.
          if (p.done && !p.error) {
            setTimeout(() => {
              setProgress((cur) => {
                const c = { ...cur }
                delete c[p.task]
                return c
              })
            }, 1500)
          }
          return next
        })
        if (p.error) toast.error(`Task failed: ${p.error}`)
        break
      }
      case "log": {
        const line: LogLine = { level: ev.level, msg: ev.msg, ts: Date.now() }
        setLogs((prev) => [...prev, line].slice(-MAX_LOGS))
        if (ev.level === "error") toast.error(ev.msg)
        break
      }
      case "setup":
        setSetup({
          whisper_exe: ev.whisper_exe,
          llama_server_exe: ev.llama_server_exe,
          llama_cli_exe: ev.llama_cli_exe ?? null,
          whisper_models: ev.whisper_models,
          llm_models: ev.llm_models,
          ready: ev.ready,
          llm_ready: ev.llm_ready,
        })
        break
      case "sessions_changed":
        setSessionsVersion((v) => v + 1)
        break
      case "models_changed":
        setModelsVersion((v) => v + 1)
        void refreshSetupInternal()
        break
      case "open_session":
        setOpenSessionRequest(ev.name)
        setSessionsVersion((v) => v + 1)
        break
    }
  }, [])

  const wsStatus = useWebSocket(onEvent)

  const refreshSetupInternal = useCallback(async () => {
    try {
      const s = await api.setupStatus()
      setSetup(s)
    } catch {
      /* ignore */
    }
  }, [])

  const refreshState = useCallback(async () => {
    try {
      setState(await api.state())
    } catch {
      /* ignore */
    }
  }, [])

  // Initial fetch (also covers the case where WS connects after first paint).
  useEffect(() => {
    void refreshState()
    void refreshSetupInternal()
  }, [refreshState, refreshSetupInternal])

  const clearOpenSessionRequest = useCallback(
    () => setOpenSessionRequest(null),
    [],
  )

  return {
    wsStatus,
    state,
    setup,
    transcript,
    progress,
    logs,
    update,
    sessionsVersion,
    modelsVersion,
    openSessionRequest,
    clearOpenSessionRequest,
    refreshSetup: refreshSetupInternal,
    refreshState,
  }
}
