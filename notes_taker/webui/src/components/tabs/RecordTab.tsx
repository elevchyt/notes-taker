import { useEffect, useRef, useState } from "react"
import {
  Download,
  HardDriveDownload,
  Loader2,
  Mic,
  MonitorSpeaker,
  Radio,
  Square,
} from "lucide-react"
import { toast } from "sonner"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Progress } from "@/components/ui/progress"
import { ScrollArea } from "@/components/ui/scroll-area"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import { useElapsed } from "@/hooks/useElapsed"
import { progressLabel, useInstaller } from "@/hooks/useInstaller"
import type { AppStore } from "@/hooks/useAppStore"
import { api, ApiError } from "@/lib/api"
import { cn, formatBytes, formatElapsed } from "@/lib/utils"

export function RecordTab({
  store,
  goToSetup,
}: {
  store: AppStore
  goToSetup: () => void
}) {
  const { state, setup, transcript } = store
  const { install, busy: installBusy, active } = useInstaller(store)
  const elapsed = useElapsed(state.elapsed, state.running)
  const [pending, setPending] = useState(false)
  const scrollRef = useRef<HTMLDivElement>(null)
  const bottomRef = useRef<HTMLDivElement>(null)
  const controlRef = useRef<HTMLDivElement>(null)
  const [controlH, setControlH] = useState<number | null>(null)
  const [captureMic, setCaptureMic] = useState(true)
  const [captureSystem, setCaptureSystem] = useState(true)

  // Auto-scroll the transcript as new lines arrive.
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" })
  }, [transcript.length])

  // Whether mic/system capture are enabled in Settings (remounts on each visit
  // to this tab, so it stays fresh after the user changes the setting).
  useEffect(() => {
    api
      .config()
      .then((c) => {
        setCaptureMic(c.audio?.capture_mic ?? true)
        setCaptureSystem(c.audio?.capture_system ?? true)
      })
      .catch(() => {})
  }, [])

  // Keep the Live transcript card just a bit taller than the control panel.
  useEffect(() => {
    const el = controlRef.current
    if (!el) return
    const ro = new ResizeObserver(() => setControlH(el.offsetHeight))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  const onStart = async () => {
    if (!setup.ready) {
      toast.error("Download the engine first", {
        description: "Set up whisper.cpp and a model in the Setup tab.",
      })
      goToSetup()
      return
    }
    setPending(true)
    try {
      const res = await api.startRecording()
      if (res.ok) toast.success("Recording started")
    } catch (e) {
      if (e instanceof ApiError && e.status === 412) {
        toast.error("Download the engine first")
        goToSetup()
      } else if (e instanceof ApiError && e.status === 409) {
        toast.error("Already recording")
      } else {
        toast.error(`Could not start: ${(e as Error).message}`)
      }
    } finally {
      setPending(false)
    }
  }

  const onStop = async () => {
    setPending(true)
    try {
      const res = await api.stopRecording()
      if (res.discarded) {
        toast.info("Recording discarded — it was shorter than 6 seconds.")
      } else {
        toast.success("Recording stopped — summarizing")
      }
    } catch (e) {
      toast.error(`Could not stop: ${(e as Error).message}`)
    } finally {
      setPending(false)
    }
  }

  const running = state.running
  const sources = running ? state.sources : []
  const micActive = sources.some((s) => /mic/i.test(s))
  const sysActive = sources.some((s) => /system|loopback|speaker/i.test(s))

  return (
    <div className="grid gap-5 lg:grid-cols-[340px_1fr] lg:items-start">
      {/* Control panel */}
      <Card ref={controlRef} className="overflow-hidden">
        <CardContent className="flex flex-col items-center gap-6 p-8">
          <div className="relative">
            {running && (
              <span className="absolute inset-0 animate-ping rounded-full bg-emerald-500/20" />
            )}
            <Button
              size="xl"
              onClick={running ? onStop : onStart}
              disabled={pending || (!running && !setup.ready)}
              variant={running ? "destructive" : "default"}
              className={cn(
                "relative h-28 w-28 rounded-full text-base shadow-xl transition-all",
                running
                  ? "shadow-red-900/40"
                  : "shadow-emerald-900/50 hover:shadow-emerald-800/60",
              )}
            >
              {pending ? (
                <Loader2 className="!h-9 !w-9 animate-spin" />
              ) : running ? (
                <Square className="!h-9 !w-9 fill-current" />
              ) : (
                <Mic className="!h-10 !w-10" />
              )}
            </Button>
          </div>

          <div className="text-center">
            <div className="font-mono text-4xl font-semibold tabular-nums tracking-tight">
              {formatElapsed(elapsed)}
            </div>
            <div className="mt-1 text-sm text-muted-foreground">
              {running
                ? "Recording in progress"
                : setup.ready
                  ? "Ready to record"
                  : "Dependencies required"}
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-center gap-2">
            <SourceChip
              icon={<Mic className="h-3 w-3" />}
              label="Microphone"
              active={micActive}
              disabled={!captureMic}
              disabledHint="Microphone capture is off. Turn it on in Settings → Audio → Capture microphone."
            />
            <SourceChip
              icon={<MonitorSpeaker className="h-3 w-3" />}
              label="System audio"
              active={sysActive}
              disabled={!captureSystem}
              disabledHint="System audio capture is off. Turn it on in Settings → Audio → Capture system audio."
            />
          </div>

          {active ? (
            // A download is in flight — always show its progress here,
            // regardless of setup readiness or which tab started it (the
            // progress lives in the shared store, so leaving and returning to
            // this tab keeps showing it).
            <div className="w-full space-y-3 rounded-lg border border-primary/30 bg-primary/5 p-4">
              <div className="space-y-2">
                <div className="flex items-center justify-between text-xs">
                  <span className="flex items-center gap-1.5 font-medium text-primary">
                    <HardDriveDownload className="h-3.5 w-3.5" />
                    {progressLabel(active)}
                  </span>
                  <span className="font-mono tabular-nums text-primary">
                    {active.pct >= 0 ? `${active.pct}%` : "working…"}
                  </span>
                </div>
                <Progress
                  value={active.pct >= 0 ? active.pct : 0}
                  indeterminate={active.pct < 0}
                />
                {active.total > 0 && (
                  <div className="text-right text-[11px] text-muted-foreground tabular-nums">
                    {formatBytes(active.read)} / {formatBytes(active.total)}
                  </div>
                )}
              </div>
              <button
                type="button"
                onClick={goToSetup}
                className="block w-full text-center text-[11px] text-muted-foreground underline-offset-2 hover:underline"
              >
                More options in Setup
              </button>
            </div>
          ) : !setup.ready ? (
            <div className="w-full space-y-3 rounded-lg border border-amber-500/30 bg-amber-500/10 p-4">
              <p className="text-center text-xs text-amber-300">
                Recording is disabled until the engine and models are
                downloaded.
              </p>
              <Button
                className="w-full gap-2"
                onClick={() => install(false)}
                disabled={installBusy}
              >
                <Download className="h-4 w-4" />
                Download Dependencies
              </Button>
              <button
                type="button"
                onClick={goToSetup}
                className="block w-full text-center text-[11px] text-muted-foreground underline-offset-2 hover:underline"
              >
                More options in Setup
              </button>
            </div>
          ) : null}
        </CardContent>
      </Card>

      {/* Live transcript — kept just a bit taller than the control panel. */}
      <Card
        className="flex flex-col"
        style={{ height: controlH != null ? controlH + 28 : 460 }}
      >
        <div className="flex items-center justify-between border-b border-border/70 px-5 py-3">
          <div className="flex items-center gap-2 text-sm font-medium">
            <Radio
              className={cn(
                "h-4 w-4",
                running ? "text-emerald-400" : "text-muted-foreground",
              )}
            />
            Live transcript
          </div>
          {running && (
            <Badge variant="success" className="gap-1">
              <span className="h-1.5 w-1.5 animate-pulse-dot rounded-full bg-emerald-400" />
              Live
            </Badge>
          )}
        </div>
        <ScrollArea ref={scrollRef} className="min-h-0 flex-1">
          <div className="space-y-2 p-5">
            {transcript.length === 0 ? (
              <div className="flex h-72 flex-col items-center justify-center gap-2 text-center text-sm text-muted-foreground">
                <Mic className="h-8 w-8 opacity-30" />
                <p>
                  {running
                    ? "Listening… transcribed text will appear here."
                    : "Start a recording to see the live transcript."}
                </p>
              </div>
            ) : (
              transcript.map((line, i) => (
                <div
                  key={i}
                  className="flex gap-3 rounded-lg px-2 py-1.5 text-sm leading-relaxed hover:bg-secondary/40"
                >
                  <span className="select-none pt-0.5 font-mono text-[11px] text-muted-foreground/70">
                    {line.ts}
                  </span>
                  <span className="text-foreground/90">{line.text}</span>
                </div>
              ))
            )}
            <div ref={bottomRef} />
          </div>
        </ScrollArea>
      </Card>
    </div>
  )
}

function SourceChip({
  icon,
  label,
  active,
  disabled = false,
  disabledHint,
}: {
  icon: React.ReactNode
  label: string
  active: boolean
  disabled?: boolean
  disabledHint?: string
}) {
  const chip = (
    <div
      className={cn(
        "flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium",
        disabled
          ? "cursor-help border-red-500/50 bg-red-500/10 text-red-400"
          : active
            ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-400"
            : "border-border bg-secondary/40 text-muted-foreground",
      )}
    >
      {icon}
      {label}
    </div>
  )
  if (disabled && disabledHint) {
    return (
      <Tooltip>
        <TooltipTrigger asChild>{chip}</TooltipTrigger>
        <TooltipContent className="max-w-[220px]">{disabledHint}</TooltipContent>
      </Tooltip>
    )
  }
  return chip
}
