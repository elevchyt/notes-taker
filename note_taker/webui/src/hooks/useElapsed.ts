import { useEffect, useRef, useState } from "react"

/**
 * Returns a locally-ticking elapsed second count. When `running` is true the
 * counter increments every second, seeded from `base` (the server's `elapsed`).
 * The seed is re-applied whenever `base` changes so we stay in sync with state.
 */
export function useElapsed(base: number, running: boolean): number {
  const [elapsed, setElapsed] = useState(base)
  const startRef = useRef<number>(Date.now())
  const baseRef = useRef<number>(base)

  // Re-seed when base or running flips.
  useEffect(() => {
    baseRef.current = base
    startRef.current = Date.now()
    setElapsed(base)
  }, [base, running])

  useEffect(() => {
    if (!running) return
    const id = setInterval(() => {
      const delta = Math.floor((Date.now() - startRef.current) / 1000)
      setElapsed(baseRef.current + delta)
    }, 1000)
    return () => clearInterval(id)
  }, [running])

  return running ? elapsed : 0
}
