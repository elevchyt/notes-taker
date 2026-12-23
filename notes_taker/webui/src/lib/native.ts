// The Android app's side of the API: the page talks to the Kotlin backend over a
// message port (MainActivity.kt) instead of HTTP and a WebSocket.
import type { WsEvent } from "./types"

interface NativePort {
  postMessage(message: string): void
  onmessage: ((e: MessageEvent<string>) => void) | null
}

declare global {
  interface Window {
    NotesTakerAndroid?: NativePort
    /** Called by Android's back button; returns true if the page handled it. */
    notesTakerBack?: () => boolean
  }
}

const port = window.NotesTakerAndroid

/** True inside the Android app. */
export const isAndroid = !!port

interface NativeReply {
  id: number
  status: number
  body: unknown
}

let nextId = 1
const waiting = new Map<number, (r: NativeReply) => void>()
const listeners = new Set<(ev: WsEvent) => void>()

if (port) {
  port.onmessage = (e) => {
    const msg = JSON.parse(e.data) as NativeReply | { event: WsEvent }
    if ("event" in msg) {
      listeners.forEach((l) => l(msg.event))
    } else {
      waiting.get(msg.id)?.(msg)
      waiting.delete(msg.id)
    }
  }
}

export function nativeRequest(
  method: string,
  path: string,
  body: unknown,
): Promise<NativeReply> {
  return new Promise((resolve) => {
    const id = nextId++
    waiting.set(id, resolve)
    port!.postMessage(JSON.stringify({ id, method, path, body }))
  })
}

/** Receives backend events, starting with the current state. */
export function nativeEvents(listener: (ev: WsEvent) => void): () => void {
  listeners.add(listener)
  port!.postMessage(JSON.stringify({ hello: true }))
  return () => listeners.delete(listener)
}

// What Android's back button closes, most recent last.
const backStack: (() => void)[] = []

window.notesTakerBack = () => {
  const close = backStack.pop()
  close?.()
  return !!close
}

/** Makes the back button call `close` until the returned function is called. */
export function onBack(close: () => void): () => void {
  backStack.push(close)
  return () => {
    const i = backStack.indexOf(close)
    if (i >= 0) backStack.splice(i, 1)
  }
}
