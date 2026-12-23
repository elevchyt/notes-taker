import { useCallback, useEffect, useRef, useState } from "react"
import { Check, Download, Eye, EyeOff, Loader2 } from "lucide-react"
import { toast } from "sonner"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Separator } from "@/components/ui/separator"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Switch } from "@/components/ui/switch"
import { Textarea } from "@/components/ui/textarea"
import type { AppStore, ProgressState } from "@/hooks/useAppStore"
import { cn } from "@/lib/utils"
import { api } from "@/lib/api"
import { LANGUAGES } from "@/lib/languages"
import { isAndroid } from "@/lib/native"
import type { AppConfig, ModelsResponse, UpdateState } from "@/lib/types"

const BACKENDS = ["local", "claude", "opencode", "ollama"]

/**
 * Pick the Whisper model that matches the chosen language. English-only (".en")
 * models can't transcribe other languages, so a non-English language switches to
 * the multilingual sibling of the same size (e.g. "base.en" -> "base"); choosing
 * English prefers the faster ".en" variant when one exists. Falls back to the
 * current model if no suitable variant is available/downloaded list.
 */
function whisperModelForLanguage(
  lang: string,
  model: string,
  available: string[],
): string {
  const has = (k: string) => available.includes(k)
  if (lang === "en") {
    if (!model.endsWith(".en") && has(`${model}.en`)) return `${model}.en`
    return model
  }
  // Any non-English language (including auto-detect) needs a multilingual model.
  if (model.endsWith(".en")) {
    const sibling = model.slice(0, -3)
    if (has(sibling)) return sibling
  }
  return model
}

export function SettingsTab({ store }: { store: AppStore }) {
  const { modelsVersion, progress } = store
  const [config, setConfig] = useState<AppConfig | null>(null)
  const [models, setModels] = useState<ModelsResponse | null>(null)
  const [saving, setSaving] = useState(false)
  const [showKey, setShowKey] = useState(false)

  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const pendingRef = useRef<Record<string, unknown>>({})

  const load = useCallback(async () => {
    try {
      const [cfg, mdl] = await Promise.all([api.config(), api.models()])
      setConfig(cfg)
      setModels(mdl)
    } catch (e) {
      toast.error(`Failed to load settings: ${(e as Error).message}`)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load, modelsVersion])

  // Debounced save of dotted-key updates.
  const flush = useCallback(async () => {
    const updates = pendingRef.current
    pendingRef.current = {}
    if (Object.keys(updates).length === 0) return
    setSaving(true)
    try {
      const updated = await api.patchConfig(updates)
      setConfig(updated)
    } catch (e) {
      toast.error(`Save failed: ${(e as Error).message}`)
    } finally {
      setSaving(false)
    }
  }, [])

  const queueSave = useCallback(
    (key: string, value: unknown) => {
      pendingRef.current[key] = value
      if (debounceRef.current) clearTimeout(debounceRef.current)
      debounceRef.current = setTimeout(() => void flush(), 400)
    },
    [flush],
  )

  // Optimistically update local config + queue a save.
  const update = useCallback(
    (dottedKey: string, value: unknown) => {
      setConfig((prev) => (prev ? setDeep(prev, dottedKey, value) : prev))
      queueSave(dottedKey, value)
    },
    [queueSave],
  )

  // Whisper reads 30 seconds at a time, and a phone has no power to waste.
  const maxChunk = isAndroid ? 25 : 120

  if (!config || !models) {
    return (
      <div className="flex h-64 items-center justify-center text-muted-foreground">
        <Loader2 className="h-5 w-5 animate-spin" />
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      {/* Reserve a fixed-height row so toggling the indicator on each autosave
          doesn't shift the whole page up/down (the "jitter"). */}
      <div className="flex h-4 items-center justify-end gap-1.5 text-xs text-muted-foreground">
        {saving && (
          <>
            <Loader2 className="h-3 w-3 animate-spin" /> Saving…
          </>
        )}
      </div>

      {/* System prompt */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">System prompt</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          <Label className="text-sm">Summarization steering</Label>
          <p className="text-xs text-muted-foreground">
            Optional instructions added to every AI summary to steer it toward
            what matters to you — e.g.{" "}
            <span className="italic">
              "Focus on budget problems and risks, and list every action item
              with an owner."
            </span>{" "}
            Leave empty for a neutral, general-purpose summary.
          </p>
          <Textarea
            value={config.summarizer.extra_instructions}
            placeholder="e.g. Emphasize budget concerns, deadlines, and decisions that need follow-up."
            rows={4}
            onChange={(e) =>
              update("summarizer.extra_instructions", e.target.value)
            }
            className="font-mono text-sm"
          />
        </CardContent>
      </Card>

      {/* Transcription */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Transcription</CardTitle>
        </CardHeader>
        <CardContent className="space-y-5">
          <Row wide label="Language" hint="Spoken language for transcription">
            <Select
              value={config.language}
              onValueChange={(v) => {
                update("language", v)
                const next = whisperModelForLanguage(
                  v,
                  config.whisper_model,
                  models.whisper.map((m) => m.key),
                )
                if (next !== config.whisper_model) {
                  update("whisper_model", next)
                  toast.info(
                    `Whisper model switched to "${next}" to match the language.`,
                  )
                }
              }}
            >
              <SelectTrigger className="w-full sm:w-[200px]">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {LANGUAGES.map((l) => (
                  <SelectItem key={l.value} value={l.value}>
                    {l.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Row>

          <Separator />

          <Row wide label="Whisper model" hint="Larger = more accurate, slower">
            <ModelSelect
              value={config.whisper_model}
              options={models.whisper.map((m) => ({
                key: m.key,
                label: `${m.key} · ${m.size_mb} MB`,
                downloaded: m.downloaded,
              }))}
              onChange={(v) => update("whisper_model", v)}
              progress={progress[`model:${config.whisper_model}`]}
              onDownload={() => void downloadModel(config.whisper_model)}
              downloaded={
                models.whisper.find((m) => m.key === config.whisper_model)
                  ?.downloaded ?? false
              }
            />
          </Row>
        </CardContent>
      </Card>

      {/* Summarization */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Summarization</CardTitle>
        </CardHeader>
        <CardContent className="space-y-5">
          {/* The others are desktop programs. */}
          {!isAndroid && (
            <>
              <Row label="Backend" hint="Where notes are generated">
                <Select
                  value={config.summarizer.backend}
                  onValueChange={(v) => update("summarizer.backend", v)}
                >
                  <SelectTrigger className="w-[200px]">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {BACKENDS.map((b) => (
                      <SelectItem key={b} value={b}>
                        {b}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </Row>
              <Separator />
            </>
          )}

          {config.summarizer.backend === "local" && (
            <>
              <Row
                wide
                label="Local LLM model"
                hint="Used for offline summaries"
              >
                <ModelSelect
                  value={config.summarizer.local_model}
                  options={models.llm.map((m) => ({
                    key: m.key,
                    label: `${m.key} · ${m.size_mb} MB`,
                    downloaded: m.downloaded,
                  }))}
                  onChange={(v) => update("summarizer.local_model", v)}
                  progress={progress[`model:${config.summarizer.local_model}`]}
                  onDownload={() =>
                    void downloadModel(config.summarizer.local_model)
                  }
                  downloaded={
                    models.llm.find(
                      (m) => m.key === config.summarizer.local_model,
                    )?.downloaded ?? false
                  }
                />
              </Row>
              <Separator />
            </>
          )}

          <Row
            label="Auto-summarize on stop"
            hint="Generate notes automatically when you stop"
          >
            <Switch
              checked={config.auto_summarize_on_stop}
              onCheckedChange={(v) => update("auto_summarize_on_stop", v)}
            />
          </Row>
        </CardContent>
      </Card>

      {/* Audio */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Audio</CardTitle>
        </CardHeader>
        <CardContent className="space-y-5">
          {!isAndroid && (
            <>
              <Row label="Capture microphone" hint="Record your own voice">
                <Switch
                  checked={config.audio.capture_mic}
                  onCheckedChange={(v) => update("audio.capture_mic", v)}
                />
              </Row>
              <Separator />
              <Row
                label="Capture system audio"
                hint="Record other participants (loopback)"
              >
                <Switch
                  checked={config.audio.capture_system}
                  onCheckedChange={(v) => update("audio.capture_system", v)}
                />
              </Row>
              <Separator />
            </>
          )}
          <Row
            wide
            label="Chunk length"
            hint={`Seconds of audio per transcription chunk (5–${maxChunk})`}
          >
            <div className="flex w-full items-center gap-3 sm:w-64">
              <input
                type="range"
                min={5}
                max={maxChunk}
                step={5}
                value={config.audio.chunk_seconds}
                onChange={(e) =>
                  update("audio.chunk_seconds", Number(e.target.value))
                }
                className="h-1.5 min-w-0 flex-1 cursor-pointer appearance-none rounded-full bg-secondary accent-emerald-500"
              />
              <Input
                type="number"
                min={5}
                max={maxChunk}
                value={config.audio.chunk_seconds}
                onChange={(e) => {
                  const n = Math.max(
                    5,
                    Math.min(maxChunk, Number(e.target.value) || 5),
                  )
                  update("audio.chunk_seconds", n)
                }}
                className="w-20 text-center tabular-nums"
              />
            </div>
          </Row>
        </CardContent>
      </Card>

      {/* Storage */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Storage</CardTitle>
        </CardHeader>
        <CardContent>
          <Row
            label="Keep audio files"
            hint="Retain recorded audio so you can play it back from a session"
          >
            <Switch
              checked={config.storage.keep_audio}
              onCheckedChange={(v) => update("storage.keep_audio", v)}
            />
          </Row>
        </CardContent>
      </Card>

      {/* Sharing (Android shares through the system instead) */}
      {!isAndroid && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Sharing</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex items-center justify-between gap-4">
              <div className="min-w-0">
                <Label className="text-sm">Pastebin API key</Label>
                <p className="mt-0.5 text-xs text-muted-foreground">
                  Needed to share a session's notes. Get a free developer key at{" "}
                  <a
                    href="https://pastebin.com/doc_api"
                    target="_blank"
                    rel="noreferrer"
                    onClick={(e) => {
                      // Running inside a Chrome --app window: hand the URL to the
                      // OS so it opens in a real browser tab, not the app window.
                      e.preventDefault()
                      api
                        .openExternal("https://pastebin.com/doc_api")
                        .catch((err) =>
                          toast.error(
                            `Could not open link: ${(err as Error).message}`,
                          ),
                        )
                    }}
                    className="cursor-pointer text-primary underline-offset-2 hover:underline"
                  >
                    pastebin.com/doc_api
                  </a>{" "}
                  (the "Your Unique Developer API Key" value).
                </p>
              </div>
              {config.sharing.pastebin_api_key ? (
                <Badge variant="success" className="shrink-0 gap-1">
                  <Check className="h-3 w-3" /> Key set
                </Badge>
              ) : (
                <Badge variant="secondary" className="shrink-0">
                  Not set
                </Badge>
              )}
            </div>
            <div className="relative">
              <Input
                type={showKey ? "text" : "password"}
                value={config.sharing.pastebin_api_key}
                placeholder="Paste your Pastebin developer API key"
                autoComplete="off"
                spellCheck={false}
                onChange={(e) =>
                  update("sharing.pastebin_api_key", e.target.value)
                }
                className="pr-10 font-mono text-sm"
              />
              <button
                type="button"
                onClick={() => setShowKey((v) => !v)}
                aria-label={showKey ? "Hide API key" : "Show API key"}
                className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
              >
                {showKey ? (
                  <EyeOff className="h-4 w-4" />
                ) : (
                  <Eye className="h-4 w-4" />
                )}
              </button>
            </div>
          </CardContent>
        </Card>
      )}

      {/* General */}
      {isAndroid ? (
        <AndroidCard update={store.update} />
      ) : (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">General</CardTitle>
          </CardHeader>
          <CardContent>
            <Row
              label="Start on login"
              hint="Launch NotesTaker automatically when you log in"
            >
              <Switch
                checked={config.start_on_login}
                onCheckedChange={(v) => update("start_on_login", v)}
              />
            </Row>
          </CardContent>
        </Card>
      )}
    </div>
  )

  async function downloadModel(key: string) {
    try {
      const res = await api.downloadModel(key)
      if (res.ok) {
        toast.success(`Downloaded ${key}`)
        await load()
      } else {
        toast.error(`Download failed: ${res.error ?? "unknown"}`)
      }
    } catch (e) {
      toast.error(`Download failed: ${(e as Error).message}`)
    }
  }
}

/** App version, updates and background permission, for the Android app. */
function AndroidCard({ update }: { update: UpdateState | null }) {
  const [exempt, setExempt] = useState<boolean | null>(null)

  useEffect(() => {
    const check = () => {
      api
        .battery()
        .then((b) => setExempt(b.exempt))
        .catch(() => {})
    }
    check()
    window.addEventListener("focus", check)
    return () => window.removeEventListener("focus", check)
  }, [])

  const status = {
    idle: "",
    checking: "Checking…",
    none: "You have the latest version",
    available: `Version ${update?.version} is available`,
    downloading: `Downloading ${update?.percent}%`,
    ready: `Version ${update?.version} is ready to install`,
    error: update?.error ?? "",
  }[update?.phase ?? "idle"]

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">App</CardTitle>
      </CardHeader>
      <CardContent className="space-y-5">
        <Row
          label={`Version ${update?.current ?? ""}`}
          hint={status || "Updates come from the project's GitHub releases"}
        >
          <Button
            size="sm"
            variant="secondary"
            disabled={
              update?.phase === "checking" || update?.phase === "downloading"
            }
            onClick={() => void api.update("check")}
          >
            Check for updates
          </Button>
        </Row>
        <Separator />
        <Row
          label="Keep running in the background"
          hint="Lets long recordings continue with the screen off"
        >
          {exempt ? (
            <Badge variant="success" className="gap-1">
              <Check className="h-3 w-3" /> Allowed
            </Badge>
          ) : (
            <Button
              size="sm"
              variant="secondary"
              onClick={() => void api.requestBatteryExemption()}
            >
              Allow
            </Button>
          )}
        </Row>
      </CardContent>
    </Card>
  )
}

function Row({
  label,
  hint,
  wide = false,
  children,
}: {
  label: string
  hint?: string
  /** The control needs its own line on a phone. */
  wide?: boolean
  children: React.ReactNode
}) {
  return (
    <div
      className={cn(
        "flex gap-x-4 gap-y-2 sm:flex-row sm:items-center sm:justify-between",
        wide ? "flex-col" : "items-center justify-between",
      )}
    >
      <div className="min-w-0">
        <Label className="text-sm">{label}</Label>
        {hint && <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p>}
      </div>
      <div className="shrink-0">{children}</div>
    </div>
  )
}

function ModelSelect({
  value,
  options,
  onChange,
  onDownload,
  downloaded,
  progress,
}: {
  value: string
  options: { key: string; label: string; downloaded: boolean }[]
  onChange: (v: string) => void
  onDownload: () => void
  downloaded: boolean
  progress?: ProgressState
}) {
  const downloading = progress && !progress.done
  return (
    <div className="flex items-center gap-2">
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger className="min-w-0 flex-1 sm:w-[220px] sm:flex-none">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {options.map((o) => (
            <SelectItem key={o.key} value={o.key}>
              <span className="flex items-center gap-2">
                {o.label}
                {o.downloaded && <Check className="h-3 w-3 text-emerald-400" />}
              </span>
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      {downloaded ? (
        <Badge variant="success" className="gap-1">
          <Check className="h-3 w-3" /> Ready
        </Badge>
      ) : (
        <Button
          size="sm"
          variant="secondary"
          onClick={onDownload}
          disabled={!!downloading}
        >
          {downloading ? (
            <>
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              {progress!.pct >= 0 ? `${progress!.pct}%` : "…"}
            </>
          ) : (
            <>
              <Download className="h-3.5 w-3.5" /> Download
            </>
          )}
        </Button>
      )}
    </div>
  )
}

/** Immutable deep set for a dotted key on a plain object tree. */
function setDeep<T extends Record<string, unknown>>(
  obj: T,
  dottedKey: string,
  value: unknown,
): T {
  const keys = dottedKey.split(".")
  const clone: Record<string, unknown> = { ...obj }
  let cur = clone
  for (let i = 0; i < keys.length - 1; i++) {
    const k = keys[i]
    const child = cur[k]
    cur[k] =
      child && typeof child === "object"
        ? { ...(child as Record<string, unknown>) }
        : {}
    cur = cur[k] as Record<string, unknown>
  }
  cur[keys[keys.length - 1]] = value
  return clone as T
}
