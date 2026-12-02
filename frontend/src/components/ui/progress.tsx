import { cn } from '@/lib/utils'

/** A labelled bar. `value` is 0..1; null means "busy, no idea how long". */
export function Progress({ label, value, className }: { label: string; value: number | null; className?: string }) {
  const percent = value === null ? null : Math.floor(value * 100)
  return (
    <div className={cn('space-y-1', className)}>
      <div className="flex justify-between gap-2 text-xs text-muted-foreground">
        <span className="min-w-0 truncate">{label}</span>
        {percent !== null && <span className="tabular-nums">{percent}%</span>}
      </div>
      <div
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent ?? undefined}
        className="h-1.5 overflow-hidden rounded-full bg-muted"
      >
        <div
          className={cn('h-full rounded-full bg-primary transition-[width] duration-200', percent === null && 'animate-pulse')}
          style={{ width: `${percent ?? 100}%` }}
        />
      </div>
    </div>
  )
}
