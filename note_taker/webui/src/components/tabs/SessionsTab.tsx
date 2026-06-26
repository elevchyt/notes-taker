import { useCallback, useEffect, useRef, useState } from "react"
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  FileText,
  FolderOpen,
  Loader2,
  RefreshCw,
  Share2,
  Sparkles,
  Timer,
  Volume2,
} from "lucide-react"
import ReactMarkdown from "react-markdown"
import remarkGfm from "remark-gfm"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import type { AppStore } from "@/hooks/useAppStore"
import { api } from "@/lib/api"
import { cn } from "@/lib/utils"
import type { SessionDetail, SessionListItem } from "@/lib/types"

const BACKENDS = ["local", "claude", "opencode", "ollama"]
const PAGE_SIZE = 20

export function SessionsTab({
  store,
  goToSettings,
}: {
  store: AppStore
  goToSettings: () => void
}) {
  const { sessionsVersion, openSessionRequest, clearOpenSessionRequest } = store
  const [sessions, setSessions] = useState<SessionListItem[]>([])
  const [total, setTotal] = useState(0)
  const [hasMore, setHasMore] = useState(false)
  const [loading, setLoading] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [selected, setSelected] = useState<string | null>(null)
  const [detail, setDetail] = useState<SessionDetail | null>(null)
  const [loadingDetail, setLoadingDetail] = useState(false)
  const [backend, setBackend] = useState("local")
  const [summarizing, setSummarizing] = useState(false)
  const [sharing, setSharing] = useState(false)
  const scrollRootRef = useRef<HTMLDivElement>(null)
  const sentinelRef = useRef<HTMLDivElement>(null)
  // null = not loaded yet; otherwise whether a Pastebin API key is configured.
  const [hasShareKey, setHasShareKey] = useState<boolean | null>(null)

  // Learn whether sharing is configured (the tab remounts on each visit, so this
  // re-runs and stays fresh after the key is set in Settings).
  useEffect(() => {
    api
      .config()
      .then((c) => setHasShareKey(!!c.sharing?.pastebin_api_key))
      .catch(() => setHasShareKey(false))
  }, [])

  // Load (or reload) the first page. Keeps the current selection if any, else
  // selects the newest session.
  const loadFirstPage = useCallback(async () => {
    setLoading(true)
    try {
      const page = await api.sessions(0, PAGE_SIZE)
      setSessions(page.items)
      setTotal(page.total)
      setHasMore(page.has_more)
      setSelected((cur) => cur ?? page.items[0]?.name ?? null)
    } catch (e) {
      toast.error(`Failed to load sessions: ${(e as Error).message}`)
    } finally {
      setLoading(false)
    }
  }, [])

  // Append the next page (infinite scroll).
  const loadMore = useCallback(async () => {
    setLoadingMore(true)
    try {
      const page = await api.sessions(sessions.length, PAGE_SIZE)
      setSessions((prev) => {
        const seen = new Set(prev.map((s) => s.name))
        return [...prev, ...page.items.filter((s) => !seen.has(s.name))]
      })
      setTotal(page.total)
      setHasMore(page.has_more)
    } catch (e) {
      toast.error(`Failed to load more sessions: ${(e as Error).message}`)
    } finally {
      setLoadingMore(false)
    }
  }, [sessions.length])

  // Initial + on sessions_changed.
  useEffect(() => {
    void loadFirstPage()
  }, [loadFirstPage, sessionsVersion])

  // Infinite scroll: load the next page when the sentinel nears the viewport.
  useEffect(() => {
    const viewport = scrollRootRef.current?.querySelector<HTMLElement>(
      "[data-radix-scroll-area-viewport]",
    )
    const sentinel = sentinelRef.current
    if (!viewport || !sentinel) return
    const obs = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting && hasMore && !loadingMore && !loading) {
          void loadMore()
        }
      },
      { root: viewport, rootMargin: "160px" },
    )
    obs.observe(sentinel)
    return () => obs.disconnect()
  }, [hasMore, loadingMore, loading, loadMore])

  // Honor open_session events.
  useEffect(() => {
    if (openSessionRequest) {
      setSelected(openSessionRequest)
      clearOpenSessionRequest()
    }
  }, [openSessionRequest, clearOpenSessionRequest])

  const loadDetail = useCallback(async (name: string) => {
    setLoadingDetail(true)
    try {
      setDetail(await api.session(name))
    } catch (e) {
      toast.error(`Failed to load session: ${(e as Error).message}`)
      setDetail(null)
    } finally {
      setLoadingDetail(false)
    }
  }, [])

  useEffect(() => {
    if (selected) void loadDetail(selected)
    else setDetail(null)
  }, [selected, loadDetail, sessionsVersion])

  const onSummarize = async () => {
    if (!selected) return
    setSummarizing(true)
    try {
      const res = await api.summarize(selected, backend)
      if (res.ok) {
        toast.success("Summary generated")
        await loadDetail(selected)
      } else {
        toast.error(`Summarize failed: ${res.error ?? "unknown error"}`)
      }
    } catch (e) {
      toast.error(`Summarize failed: ${(e as Error).message}`)
    } finally {
      setSummarizing(false)
    }
  }

  const onShare = async () => {
    if (!selected) return
    if (!detail?.summary) {
      toast.error("Nothing to share yet", {
        description: "Summarize the session first, then share the notes.",
      })
      return
    }
    if (hasShareKey === false) {
      toast.warning("Pastebin API key required", {
        description: "Add your key in Settings → Sharing to share notes.",
        action: { label: "Open Settings", onClick: () => goToSettings() },
      })
      return
    }
    setSharing(true)
    try {
      // Non-2xx responses (bad/empty key, rate limit…) throw with the backend's
      // message, so the catch surfaces them as error toasts.
      const res = await api.shareSession(selected)
      const url = res.raw_url || res.url
      if (url) {
        let copied = false
        try {
          await navigator.clipboard.writeText(url)
          copied = true
        } catch {
          /* clipboard may be unavailable; still show the link */
        }
        toast.success(
          copied ? "Shared — link copied to clipboard" : "Shared to Pastebin",
          {
            description: url,
            action: { label: "Open", onClick: () => window.open(url, "_blank") },
          },
        )
      } else {
        toast.success("Shared to Pastebin")
      }
    } catch (e) {
      toast.error(`Share failed: ${(e as Error).message}`)
    } finally {
      setSharing(false)
    }
  }

  const onOpenFolder = async () => {
    if (!selected) return
    try {
      await api.openFolder("session", selected)
    } catch (e) {
      toast.error(`Could not open folder: ${(e as Error).message}`)
    }
  }

  return (
    <div className="grid gap-5 lg:grid-cols-[300px_1fr]">
      {/* Session list */}
      <Card className="flex h-[640px] flex-col">
        <div className="flex items-center justify-between border-b border-border/70 px-4 py-3">
          <span className="text-sm font-medium">
            Sessions
            <span className="ml-1.5 text-xs text-muted-foreground">
              ({total})
            </span>
          </span>
          <Button
            variant="ghost"
            size="icon"
            className="h-7 w-7"
            onClick={() => loadFirstPage()}
          >
            <RefreshCw className="h-3.5 w-3.5" />
          </Button>
        </div>
        <ScrollArea ref={scrollRootRef} className="flex-1">
          <div className="space-y-1 p-2">
            {loading && sessions.length === 0 ? (
              Array.from({ length: 6 }).map((_, i) => (
                <SessionSkeleton key={i} />
              ))
            ) : sessions.length === 0 ? (
              <p className="px-3 py-8 text-center text-sm text-muted-foreground">
                No sessions yet.
              </p>
            ) : (
              sessions.map((s) => (
                <button
                  key={s.name}
                  onClick={() => setSelected(s.name)}
                  className={cn(
                    "w-full rounded-lg px-3 py-2.5 text-left transition-colors",
                    selected === s.name
                      ? "bg-primary/15 ring-1 ring-primary/40"
                      : "hover:bg-secondary/60",
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-sm font-medium">
                      {s.title}
                    </span>
                    {s.summarized && (
                      <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
                    )}
                  </div>
                  <div className="mt-1 flex items-center gap-3 text-[11px] text-muted-foreground">
                    <span className="flex items-center gap-1">
                      <Clock className="h-3 w-3" />
                      {formatStarted(s.started_at)}
                    </span>
                    {s.duration != null && (
                      <span className="flex items-center gap-1">
                        <Timer className="h-3 w-3" />
                        {formatDuration(s.duration)}
                      </span>
                    )}
                  </div>
                </button>
              ))
            )}
            {/* Infinite-scroll sentinel + loading skeletons */}
            {(hasMore || loadingMore) && (
              <div className="space-y-1">
                {loadingMore &&
                  Array.from({ length: 3 }).map((_, i) => (
                    <SessionSkeleton key={`more-${i}`} />
                  ))}
                <div ref={sentinelRef} className="h-1" />
              </div>
            )}
          </div>
        </ScrollArea>
      </Card>

      {/* Detail */}
      <Card className="flex h-[640px] flex-col">
        {!selected ? (
          <div className="flex flex-1 flex-col items-center justify-center gap-2 text-muted-foreground">
            <FileText className="h-8 w-8 opacity-30" />
            <p className="text-sm">Select a session to view it.</p>
          </div>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-2 border-b border-border/70 px-5 py-3">
              <div className="mr-auto min-w-0">
                <h2 className="truncate text-base font-semibold">
                  {detail?.name ?? selected}
                </h2>
                {detail && (
                  <p className="text-xs text-muted-foreground">
                    {String((detail.meta as { title?: string }).title ?? "")}
                  </p>
                )}
              </div>

              <Select value={backend} onValueChange={setBackend}>
                <SelectTrigger className="h-8 w-[130px] text-xs">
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

              <Button
                variant="secondary"
                size="sm"
                onClick={onSummarize}
                disabled={summarizing}
              >
                {summarizing ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Sparkles className="h-3.5 w-3.5" />
                )}
                {detail?.summary ? "Re-summarize" : "Summarize"}
              </Button>

              <Button
                variant={hasShareKey === false ? "outline" : "secondary"}
                size="sm"
                onClick={onShare}
                disabled={sharing || !detail?.summary}
                title={
                  !detail?.summary
                    ? "Summarize the session first"
                    : hasShareKey === false
                      ? "Add a Pastebin API key in Settings → Sharing to share"
                      : "Share these notes to Pastebin"
                }
                className={cn(
                  hasShareKey === false &&
                    detail?.summary &&
                    "border-amber-500/40 text-amber-300 hover:text-amber-200",
                )}
              >
                {sharing ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : hasShareKey === false ? (
                  <AlertTriangle className="h-3.5 w-3.5" />
                ) : (
                  <Share2 className="h-3.5 w-3.5" />
                )}
                Share
              </Button>

              <Button variant="outline" size="sm" onClick={onOpenFolder}>
                <FolderOpen className="h-3.5 w-3.5" />
                Open folder
              </Button>
            </div>

            {loadingDetail ? (
              <div className="flex flex-1 items-center justify-center text-muted-foreground">
                <Loader2 className="h-5 w-5 animate-spin" />
              </div>
            ) : (
              <>
                {detail?.has_audio && (
                  <div className="px-4 pt-4">
                    <div className="rounded-lg border border-border/60 bg-background/30 p-3">
                      <div className="mb-2 flex items-center gap-2 text-xs font-medium text-muted-foreground">
                        <Volume2 className="h-3.5 w-3.5" /> Recording
                      </div>
                      <audio
                        controls
                        preload="metadata"
                        className="h-10 w-full"
                        src={api.audioUrl(detail.name)}
                      />
                    </div>
                  </div>
                )}
                <Tabs
                  defaultValue="notes"
                  className="flex min-h-0 flex-1 flex-col p-4"
                >
                <TabsList className="self-start">
                  <TabsTrigger value="notes">
                    <Sparkles className="h-3.5 w-3.5" /> Summary
                  </TabsTrigger>
                  <TabsTrigger value="transcript">
                    <FileText className="h-3.5 w-3.5" /> Transcript
                  </TabsTrigger>
                </TabsList>

                <TabsContent
                  value="notes"
                  className="mt-3 flex-1 overflow-hidden"
                >
                  <ScrollArea className="h-full rounded-lg border border-border/60 bg-background/30 p-5">
                    {detail?.summary ? (
                      <div className="prose-notes">
                        <ReactMarkdown remarkPlugins={[remarkGfm]}>
                          {detail.summary}
                        </ReactMarkdown>
                      </div>
                    ) : (
                      <div className="flex h-full flex-col items-center justify-center gap-2 py-16 text-center text-sm text-muted-foreground">
                        <Sparkles className="h-7 w-7 opacity-30" />
                        <p>
                          No notes yet. Click{" "}
                          <span className="font-medium text-foreground">
                            Summarize
                          </span>{" "}
                          to generate them.
                        </p>
                      </div>
                    )}
                  </ScrollArea>
                </TabsContent>

                <TabsContent
                  value="transcript"
                  className="mt-3 flex-1 overflow-hidden"
                >
                  <ScrollArea className="h-full rounded-lg border border-border/60 bg-background/30 p-5">
                    {detail?.transcript ? (
                      <pre className="whitespace-pre-wrap break-words font-sans text-sm leading-relaxed text-foreground/90">
                        {detail.transcript}
                      </pre>
                    ) : (
                      <p className="py-16 text-center text-sm text-muted-foreground">
                        No transcript text.
                      </p>
                    )}
                  </ScrollArea>
                </TabsContent>
                </Tabs>
              </>
            )}
          </>
        )}
      </Card>
    </div>
  )
}

function SessionSkeleton() {
  return (
    <div className="w-full rounded-lg px-3 py-2.5">
      <div className="flex items-center justify-between gap-2">
        <Skeleton className="h-4 w-32" />
      </div>
      <div className="mt-2 flex items-center gap-3">
        <Skeleton className="h-3 w-20" />
        <Skeleton className="h-3 w-6" />
      </div>
    </div>
  )
}

/** Parse a session timestamp ("YYYYMMDD-HHMMSS"), falling back to ISO/Date. */
function parseSessionTs(value: string | null): Date | null {
  if (!value) return null
  const m = /^(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})$/.exec(value)
  if (m) {
    const [, y, mo, d, h, mi, s] = m
    return new Date(+y, +mo - 1, +d, +h, +mi, +s)
  }
  const d = new Date(value)
  return isNaN(d.getTime()) ? null : d
}

function formatStarted(value: string | null): string {
  const d = parseSessionTs(value)
  if (!d) return value ?? "—"
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  })
}

/** Compact recording length, e.g. "45s", "3m 24s", "1h 5m". */
function formatDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const sec = s % 60
  if (h > 0) return `${h}h ${m}m`
  if (m > 0) return `${m}m ${sec}s`
  return `${sec}s`
}
