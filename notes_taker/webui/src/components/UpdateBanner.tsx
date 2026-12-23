import { Download, Loader2 } from "lucide-react"

import { Button } from "@/components/ui/button"
import { api } from "@/lib/api"
import type { UpdateState } from "@/lib/types"

/** Offers a newer version of the Android app. */
export function UpdateBanner({ update }: { update: UpdateState | null }) {
  if (
    !update ||
    !["available", "downloading", "ready"].includes(update.phase)
  ) {
    return null
  }
  const { phase, version, percent } = update

  const onClick = async () => {
    if (phase === "available") {
      const after = await api.update("download")
      if (after.phase !== "ready") return
    }
    await api.update("install")
  }

  return (
    <div className="flex items-center gap-3 border-b border-primary/30 bg-primary/10 px-4 py-2 text-sm">
      <span className="min-w-0 flex-1">Version {version} is available</span>
      <Button
        size="sm"
        onClick={() => void onClick()}
        disabled={phase === "downloading"}
      >
        {phase === "downloading" ? (
          <>
            <Loader2 className="h-3.5 w-3.5 animate-spin" /> {percent}%
          </>
        ) : (
          <>
            <Download className="h-3.5 w-3.5" />
            {phase === "ready" ? "Install" : "Update"}
          </>
        )}
      </Button>
    </div>
  )
}
