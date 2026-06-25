import { useEffect, useState } from "react"
import {
  AlertCircle,
  CheckCircle2,
  Download,
  FolderOpen,
  HardDriveDownload,
  Package,
  Terminal,
  XCircle,
} from "lucide-react"
import { toast } from "sonner"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Progress } from "@/components/ui/progress"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Separator } from "@/components/ui/separator"
import type { AppStore } from "@/hooks/useAppStore"
import { api } from "@/lib/api"
import { cn, formatBytes } from "@/lib/utils"

export function SetupTab({ store }: { store: AppStore }) {
  const { setup, progress, logs, refreshSetup } = store
  const [installing, setInstalling] = useState(false)

  useEffect(() => {
    void refreshSetup()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const setupProgress = progress["setup"]
  // Any model:* download currently in flight.
  const activeModel = Object.entries(progress).find(
    ([k, p]) => k.startsWith("model:") && !p.done,
  )?.[1]
  const active = setupProgress && !setupProgress.done ? setupProgress : activeModel

  const install = async (skipLlm: boolean) => {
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

  const openInstall = async () => {
    try {
      await api.openFolder("install")
    } catch (e) {
      toast.error(`Could not open folder: ${(e as Error).message}`)
    }
  }

  const busy = installing || !!active

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      {/* Status overview */}
      <Card>
        <CardHeader className="flex-row items-center justify-between space-y-0">
          <CardTitle className="text-base">Dependencies</CardTitle>
          {setup.ready ? (
            <Badge variant="success" className="gap-1">
              <CheckCircle2 className="h-3.5 w-3.5" /> Ready to record
            </Badge>
          ) : (
            <Badge variant="destructive" className="gap-1">
              <AlertCircle className="h-3.5 w-3.5" /> Not set up
            </Badge>
          )}
        </CardHeader>
        <CardContent className="space-y-3">
          <StatusRow
            icon={<Terminal className="h-4 w-4" />}
            label="whisper.cpp engine"
            ok={!!setup.whisper_exe}
            detail={setup.whisper_exe ?? "Not installed"}
          />
          <StatusRow
            icon={<Terminal className="h-4 w-4" />}
            label="llama-server (local LLM)"
            ok={!!setup.llama_server_exe}
            detail={setup.llama_server_exe ?? "Not installed"}
          />
          <StatusRow
            icon={<Package className="h-4 w-4" />}
            label="Whisper models"
            ok={setup.whisper_models.length > 0}
            detail={
              setup.whisper_models.length
                ? setup.whisper_models.join(", ")
                : "None downloaded"
            }
          />
          <StatusRow
            icon={<Package className="h-4 w-4" />}
            label="LLM models"
            ok={setup.llm_models.length > 0}
            detail={
              setup.llm_models.length
                ? setup.llm_models.join(", ")
                : "None downloaded"
            }
          />
        </CardContent>
      </Card>

      {/* Progress */}
      {active && (
        <Card className="border-primary/30 bg-primary/5">
          <CardContent className="space-y-3 p-5">
            <div className="flex items-center justify-between text-sm">
              <span className="flex items-center gap-2 font-medium">
                <HardDriveDownload className="h-4 w-4 text-primary" />
                {active.task === "setup"
                  ? "Installing engine & models"
                  : `Downloading ${active.task.replace("model:", "")}`}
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
              <div className="flex justify-end text-xs text-muted-foreground tabular-nums">
                {formatBytes(active.read)} / {formatBytes(active.total)}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* Actions */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Install</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-muted-foreground">
            Downloads the whisper.cpp engine, a local LLM (llama-server), and the
            default models. Everything runs offline once installed.
          </p>
          <div className="flex flex-wrap gap-3">
            <Button
              size="lg"
              onClick={() => install(false)}
              disabled={busy}
              className="gap-2"
            >
              <Download className="h-4 w-4" />
              Download everything
            </Button>
            <Button
              size="lg"
              variant="secondary"
              onClick={() => install(true)}
              disabled={busy}
            >
              Binaries only
            </Button>
            <Button
              size="lg"
              variant="outline"
              onClick={openInstall}
              className="ml-auto"
            >
              <FolderOpen className="h-4 w-4" />
              Open install folder
            </Button>
          </div>
        </CardContent>
      </Card>

      {/* Live log */}
      <Card className="flex flex-col">
        <CardHeader className="pb-3">
          <CardTitle className="flex items-center gap-2 text-sm">
            <Terminal className="h-4 w-4" /> Activity log
          </CardTitle>
        </CardHeader>
        <Separator />
        <ScrollArea className="h-48">
          <div className="space-y-0.5 p-4 font-mono text-xs">
            {logs.length === 0 ? (
              <p className="text-muted-foreground">No activity yet.</p>
            ) : (
              logs.map((l, i) => (
                <div
                  key={i}
                  className={cn(
                    "flex gap-2",
                    l.level === "error"
                      ? "text-destructive"
                      : l.level === "warning"
                        ? "text-amber-400"
                        : "text-muted-foreground",
                  )}
                >
                  <span className="opacity-60">
                    {new Date(l.ts).toLocaleTimeString()}
                  </span>
                  <span className="break-all text-foreground/80">{l.msg}</span>
                </div>
              ))
            )}
          </div>
        </ScrollArea>
      </Card>
    </div>
  )
}

function StatusRow({
  icon,
  label,
  ok,
  detail,
}: {
  icon: React.ReactNode
  label: string
  ok: boolean
  detail: string
}) {
  return (
    <div className="flex items-center gap-3 rounded-lg border border-border/60 bg-background/30 px-4 py-3">
      <div className={cn(ok ? "text-emerald-400" : "text-muted-foreground")}>
        {icon}
      </div>
      <div className="min-w-0 flex-1">
        <div className="text-sm font-medium">{label}</div>
        <div className="truncate text-xs text-muted-foreground">{detail}</div>
      </div>
      {ok ? (
        <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-400" />
      ) : (
        <XCircle className="h-5 w-5 shrink-0 text-muted-foreground/50" />
      )}
    </div>
  )
}
