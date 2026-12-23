import { useEffect, useState } from "react"
import { Download, ListChecks, Mic, Settings } from "lucide-react"

import { TopBar } from "@/components/TopBar"
import { RecordTab } from "@/components/tabs/RecordTab"
import { SessionsTab } from "@/components/tabs/SessionsTab"
import { SettingsTab } from "@/components/tabs/SettingsTab"
import { SetupTab } from "@/components/tabs/SetupTab"
import { Badge } from "@/components/ui/badge"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { UpdateBanner } from "@/components/UpdateBanner"
import { useAppStore } from "@/hooks/useAppStore"
import { cn } from "@/lib/utils"

const NAV_ITEM =
  "h-full flex-col gap-1 text-[11px] sm:h-auto sm:flex-row sm:gap-2 sm:text-sm"

type TabKey = "record" | "sessions" | "settings" | "setup"

export default function App() {
  const store = useAppStore()
  const [tab, setTab] = useState<TabKey>("record")

  // When an open_session event arrives, jump to the Sessions tab.
  useEffect(() => {
    if (store.openSessionRequest) setTab("sessions")
  }, [store.openSessionRequest])

  // Each tab starts at its top, not where the last one was scrolled to.
  useEffect(() => window.scrollTo(0, 0), [tab])

  const needsSetup = !store.setup.ready

  return (
    <TooltipProvider delayDuration={200}>
      <div className="flex min-h-screen flex-col">
        <TopBar store={store} />
        <UpdateBanner update={store.update} />

        <main className="mx-auto w-full max-w-6xl flex-1 px-3 pb-20 pt-3 sm:px-6 sm:py-6">
          <Tabs
            value={tab}
            onValueChange={(v) => setTab(v as TabKey)}
            className="w-full"
          >
            {/* A bottom bar within thumb's reach on phones, tabs on top elsewhere. */}
            <TabsList className="fixed inset-x-0 bottom-0 z-40 grid h-16 grid-cols-4 rounded-none border-t border-border bg-card p-1 sm:static sm:mb-2 sm:inline-flex sm:h-10 sm:rounded-lg sm:border-0 sm:bg-secondary/60">
              <TabsTrigger value="record" className={NAV_ITEM}>
                <Mic className="h-4 w-4" /> Record
              </TabsTrigger>
              <TabsTrigger value="sessions" className={NAV_ITEM}>
                <ListChecks className="h-4 w-4" /> Sessions
              </TabsTrigger>
              <TabsTrigger value="settings" className={NAV_ITEM}>
                <Settings className="h-4 w-4" /> Settings
              </TabsTrigger>
              <TabsTrigger value="setup" className={cn("relative", NAV_ITEM)}>
                <Download className="h-4 w-4" /> Setup
                {needsSetup && (
                  <Badge
                    variant="destructive"
                    className="absolute right-3 top-1 h-4 px-1.5 py-0 text-[10px] sm:static sm:ml-1"
                  >
                    !
                  </Badge>
                )}
              </TabsTrigger>
            </TabsList>

            <TabsContent value="record">
              <RecordTab store={store} goToSetup={() => setTab("setup")} />
            </TabsContent>
            <TabsContent value="sessions">
              <SessionsTab
                store={store}
                goToSettings={() => setTab("settings")}
              />
            </TabsContent>
            <TabsContent value="settings">
              <SettingsTab store={store} />
            </TabsContent>
            <TabsContent value="setup">
              <SetupTab store={store} />
            </TabsContent>
          </Tabs>
        </main>
      </div>

      <Toaster richColors closeButton mobileOffset={{ bottom: 76 }} />
    </TooltipProvider>
  )
}
