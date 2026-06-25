import { Mic } from "lucide-react"

import { cn } from "@/lib/utils"

/** White microphone on a green gradient — matches the desktop app icon. */
export function MicLogo({ className }: { className?: string }) {
  return (
    <div
      className={cn(
        "flex items-center justify-center rounded-xl bg-gradient-to-br from-emerald-500 to-green-600 shadow-lg shadow-emerald-900/40",
        className,
      )}
    >
      <Mic className="h-1/2 w-1/2 text-white" strokeWidth={2.4} />
    </div>
  )
}
