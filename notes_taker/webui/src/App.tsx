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
import { useAppStore } from "@/hooks/useAppStore"

type TabKey = "record" | "sessions" | "settings" | "setup"

export default function App() {
  const store = useAppStore()
  const [tab, setTab] = useState<TabKey>("record")

  // When an open_session event arrives, jump to the Sessions tab.
  useEffect(() => {
    if (store.openSessionRequest) setTab("sessions")
  }, [store.openSessionRequest])

  const needsSetup = !store.setup.ready

  return (
    <TooltipProvider delayDuration={200}>
      <div className="flex min-h-screen flex-col">
        <TopBar store={store} />

        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6">
          <Tabs
            value={tab}
            onValueChange={(v) => setTab(v as TabKey)}
            className="w-full"
          >
            <TabsList className="mb-2">
              <TabsTrigger value="record">
                <Mic className="h-4 w-4" /> Record
              </TabsTrigger>
              <TabsTrigger value="sessions">
                <ListChecks className="h-4 w-4" /> Sessions
              </TabsTrigger>
              <TabsTrigger value="settings">
                <Settings className="h-4 w-4" /> Settings
              </TabsTrigger>
              <TabsTrigger value="setup" className="relative">
                <Download className="h-4 w-4" /> Setup
                {needsSetup && (
                  <Badge
                    variant="destructive"
                    className="ml-1 h-4 px-1.5 py-0 text-[10px]"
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
              <SessionsTab store={store} goToSettings={() => setTab("settings")} />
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

      <Toaster richColors closeButton />
    </TooltipProvider>
  )
}
