import { useEffect, useRef, useState } from "react"
import { isAndroid, nativeEvents } from "@/lib/native"
import type { WsEvent } from "@/lib/types"

const RECONNECT_MS = 1500

export type WsStatus = "connecting" | "open" | "closed"

/**
 * Connects to the backend WebSocket at /ws with auto-reconnect.
 * In the Android app the same events come from the native backend instead.
 * Inbound JSON events are passed to the (stable) `onEvent` callback.
 */
export function useWebSocket(onEvent: (ev: WsEvent) => void): WsStatus {
  const [status, setStatus] = useState<WsStatus>("connecting")
  const handlerRef = useRef(onEvent)
  handlerRef.current = onEvent

  useEffect(() => {
    if (isAndroid) {
      setStatus("open")
      return nativeEvents((ev) => handlerRef.current(ev))
    }

    let ws: WebSocket | null = null
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null
    let keepAlive: ReturnType<typeof setInterval> | null = null
    let closedByUs = false

    const connect = () => {
      setStatus("connecting")
      const proto = location.protocol === "https:" ? "wss" : "ws"
      ws = new WebSocket(`${proto}://${location.host}/ws`)

      ws.onopen = () => {
        setStatus("open")
        // Light keep-alive so the backend's receive loop has traffic.
        keepAlive = setInterval(() => {
          try {
            ws?.readyState === WebSocket.OPEN && ws.send("ping")
          } catch {
            /* ignore */
          }
        }, 25000)
      }

      ws.onmessage = (e) => {
        try {
          const data = JSON.parse(e.data) as WsEvent
          handlerRef.current(data)
        } catch {
          /* ignore malformed frames */
        }
      }

      const scheduleReconnect = () => {
        setStatus("closed")
        if (keepAlive) {
          clearInterval(keepAlive)
          keepAlive = null
        }
        if (!closedByUs && !reconnectTimer) {
          reconnectTimer = setTimeout(() => {
            reconnectTimer = null
            connect()
          }, RECONNECT_MS)
        }
      }

      ws.onclose = scheduleReconnect
      ws.onerror = () => {
        try {
          ws?.close()
        } catch {
          /* ignore */
        }
      }
    }

    connect()

    return () => {
      closedByUs = true
      if (reconnectTimer) clearTimeout(reconnectTimer)
      if (keepAlive) clearInterval(keepAlive)
      try {
        ws?.close()
      } catch {
        /* ignore */
      }
    }
  }, [])

  return status
}
