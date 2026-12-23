import { useState } from "react"
import { toast } from "sonner"

import { api } from "@/lib/api"
import { isAndroid } from "@/lib/native"
import type { AppStore, ProgressState } from "@/hooks/useAppStore"

export interface Installer {
  /** Start an install. `skipLlm` downloads the engine + whisper model only. */
  install: (skipLlm?: boolean) => Promise<void>
  /** True while an install request is in flight or a download is running. */
  busy: boolean
  /** The active setup/model download progress, if any. */
  active: ProgressState | undefined
}

/**
 * Shared "download dependencies" action. Both the Setup tab and the Record tab
 * trigger the same backend install and watch the same WebSocket progress, so the
 * download can be started from either place and the UI stays in sync.
 */
export function useInstaller(store: AppStore): Installer {
  const { progress, refreshSetup } = store
  const [installing, setInstalling] = useState(false)

  const setupProgress = progress["setup"]
  // Any model:* download currently in flight.
  const activeModel = Object.entries(progress).find(
    ([k, p]) => k.startsWith("model:") && !p.done,
  )?.[1]
  const active =
    setupProgress && !setupProgress.done ? setupProgress : activeModel
  const busy = installing || !!active

  const install = async (skipLlm = false) => {
    setInstalling(true)
    try {
      const res = await api.installSetup(skipLlm)
      if (res.ok) {
        toast.success("Setup complete")
      } else {
        toast.error(`Setup failed: ${res.error ?? "unknown error"}`)
      }
      await refreshSetup()
    } catch (e) {
      toast.error(`Setup failed: ${(e as Error).message}`)
    } finally {
      setInstalling(false)
    }
  }

  return { install, busy, active }
}

/** Human label for an active install/download progress task. */
export function progressLabel(active: ProgressState): string {
  return active.task === "setup"
    ? isAndroid
      ? "Downloading models"
      : "Installing engine & models"
    : `Downloading ${active.task.replace("model:", "")}`
}
