import { Loader2, WifiOff } from "lucide-react"

import { MicLogo } from "@/components/MicLogo"
import { Badge } from "@/components/ui/badge"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import { useElapsed } from "@/hooks/useElapsed"
import type { AppStore } from "@/hooks/useAppStore"
import { cn, formatElapsed } from "@/lib/utils"

export function TopBar({ store }: { store: AppStore }) {
  const { state, wsStatus, progress } = store
  const elapsed = useElapsed(state.elapsed, state.running)
  const activeTask = Object.values(progress).find((p) => !p.done)
  const busy = !!state.busy || !!activeTask

  return (
    <header className="sticky top-0 z-30 border-b border-border/70 bg-background/80 backdrop-blur-xl">
      <div className="mx-auto flex h-14 max-w-6xl sm:h-16 items-center gap-3 px-4 sm:px-6">
        <MicLogo className="h-8 w-8 sm:h-9 sm:w-9" />
        <div className="flex flex-col leading-tight">
          <span className="text-base font-semibold tracking-tight">
            NotesTaker
          </span>
          <span className="hidden text-[11px] text-muted-foreground sm:inline">
            Local AI meeting transcriber
          </span>
        </div>

        <div className="ml-auto flex items-center gap-3">
          {busy && (
            <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <Loader2 className="h-3.5 w-3.5 animate-spin text-primary" />
              <span className="hidden sm:inline">
                {state.busy ||
                  (activeTask
                    ? activeTask.task.startsWith("model:")
                      ? "Downloading"
                      : "Working"
                    : "")}
              </span>
            </div>
          )}

          {wsStatus !== "open" && (
            <Tooltip>
              <TooltipTrigger asChild>
                <Badge variant="destructive" className="gap-1">
                  <WifiOff className="h-3 w-3" />
                  <span className="hidden sm:inline">Reconnecting</span>
                </Badge>
              </TooltipTrigger>
              <TooltipContent>
                Lost connection to the local backend — retrying…
              </TooltipContent>
            </Tooltip>
          )}

          <StatusPill running={state.running} elapsed={elapsed} />
        </div>
      </div>
    </header>
  )
}

function StatusPill({
  running,
  elapsed,
}: {
  running: boolean
  elapsed: number
}) {
  return (
    <div
      className={cn(
        "flex items-center gap-2 rounded-full border px-3 py-1.5 text-sm font-medium tabular-nums transition-colors",
        running
          ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-400"
          : "border-border bg-secondary/50 text-muted-foreground",
      )}
    >
      <span
        className={cn(
          "h-2 w-2 rounded-full",
          running
            ? "animate-pulse-dot bg-emerald-400 shadow-[0_0_8px] shadow-emerald-400"
            : "bg-muted-foreground/60",
        )}
      />
      {running ? (
        <>
          <span>Recording</span>
          <span className="text-emerald-300/90">{formatElapsed(elapsed)}</span>
        </>
      ) : (
        <span>Idle</span>
      )}
    </div>
  )
}
