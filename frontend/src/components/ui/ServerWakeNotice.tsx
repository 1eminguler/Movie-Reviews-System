import { useSyncExternalStore } from 'react'
import { isServerSlow, subscribeWakeStatus } from '../../api/wakeStatus.ts'
import { IS_DEMO } from '../../config.ts'

// Bir istek birkaç saniyeden uzun sürdüğünde görünür: ücretsiz sunucu boşta uyur, ilk yanıt gecikebilir
export default function ServerWakeNotice() {
  const slow = useSyncExternalStore(subscribeWakeStatus, isServerSlow, () => false)
  if (IS_DEMO || !slow) return null
  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed bottom-5 left-1/2 z-50 flex w-[min(92vw,420px)] -translate-x-1/2 items-start gap-3 rounded-2xl border border-line bg-panel/95 px-4 py-3 text-[13px] leading-relaxed text-mute shadow-lg backdrop-blur"
    >
      <span className="mt-1.5 size-2 shrink-0 animate-pulse rounded-full bg-accent" aria-hidden="true" />
      <p>
        <span className="font-medium text-ink">Waking up the server…</span> It sleeps when idle, so the first
        load can take up to a minute.
      </p>
    </div>
  )
}
