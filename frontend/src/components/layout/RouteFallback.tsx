import Skeleton from '../ui/Skeleton.tsx'

export default function RouteFallback() {
  return (
    <div
      role="status"
      aria-live="polite"
      className="min-h-[60vh] bg-night px-[clamp(16px,2.5vw,48px)] py-10 text-mute"
    >
      <span className="sr-only">Loading…</span>
      <div className="space-y-4">
        <Skeleton className="h-8 w-1/3" />
        <Skeleton variant="text" className="w-2/3" />
        <Skeleton variant="text" className="w-1/2" />
        <Skeleton className="mt-6 h-64 w-full" rounded="lg" />
      </div>
    </div>
  )
}
