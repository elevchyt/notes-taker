import { cn } from "@/lib/utils"

/** A pulsing placeholder block shown while content is loading. */
function Skeleton({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn("animate-pulse rounded-md bg-secondary/70", className)}
      {...props}
    />
  )
}

export { Skeleton }
