// Uzun süren istekleri izler: boşta uyuyan backend uyanırken arayüz "sunucu uyanıyor" bildirimi gösterir
const SLOW_AFTER_MS = 5_000

const timers = new WeakMap<object, ReturnType<typeof setTimeout>>()
const slowRequests = new WeakSet<object>()
const listeners = new Set<() => void>()
let slowCount = 0

function setSlowCount(next: number): void {
  slowCount = Math.max(0, next)
  for (const listener of listeners) listener()
}

export function trackRequestStart(config: object): void {
  const timer = setTimeout(() => {
    timers.delete(config)
    slowRequests.add(config)
    setSlowCount(slowCount + 1)
  }, SLOW_AFTER_MS)
  timers.set(config, timer)
}

export function trackRequestEnd(config: object | undefined): void {
  if (!config) return
  const timer = timers.get(config)
  if (timer !== undefined) {
    clearTimeout(timer)
    timers.delete(config)
  }
  if (slowRequests.delete(config)) {
    setSlowCount(slowCount - 1)
  }
}

export function subscribeWakeStatus(listener: () => void): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export function isServerSlow(): boolean {
  return slowCount > 0
}
