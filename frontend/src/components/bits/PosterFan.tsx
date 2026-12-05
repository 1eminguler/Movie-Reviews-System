// React Bits BounceCards bileşeninden (MIT + Commons Clause) uyarlandı
// oxlint-disable
import { useEffect, useRef } from 'react'
import { TMDB_IMAGE_BASE } from '../../config.ts'
import './PosterFan.css'

interface PosterFanProps {
  posters: string[]
  parentHovered?: boolean
  cardWidth?: number
  className?: string
}

interface Slot {
  x: number
  y: number
  rotate: number
}

interface Body {
  x: number
  y: number
  rotate: number
  scale: number
  vx: number
  vy: number
  vr: number
  vs: number
}

const SLOTS_BY_COUNT: Record<number, Slot[]> = {
  1: [{ x: 0, y: 0, rotate: 0 }],
  2: [
    { x: -36, y: 4, rotate: -5 },
    { x: 36, y: 4, rotate: 5 },
  ],
  3: [
    { x: -68, y: 9, rotate: -7 },
    { x: 0, y: -3, rotate: 0 },
    { x: 68, y: 9, rotate: 7 },
  ],
  4: [
    { x: -96, y: 12, rotate: -8 },
    { x: -32, y: 2, rotate: -3 },
    { x: 32, y: 2, rotate: 3 },
    { x: 96, y: 12, rotate: 8 },
  ],
}

export default function PosterFan({
  posters,
  parentHovered = false,
  cardWidth = 120,
  className = '',
}: PosterFanProps) {
  const rootRef = useRef<HTMLDivElement>(null)
  const cardRefs = useRef<(HTMLDivElement | null)[]>([])
  const wakeRef = useRef<(() => void) | null>(null)

  const items = posters.slice(0, 4)
  const slots = SLOTS_BY_COUNT[items.length] ?? SLOTS_BY_COUNT[4]

  const settingsRef = useRef({ slots, cardWidth, parentHovered })
  settingsRef.current = { slots, cardWidth, parentHovered }

  useEffect(() => {
    const root = rootRef.current
    if (!root) return undefined

    const reduce =
      window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
    const bodies: Body[] = []
    const state = { hovered: -1, layer: -1 }
    let raf = 0
    let last = performance.now()
    let alive = true

    const ensureBody = (i: number): Body => {
      if (!bodies[i]) {
        const slot = settingsRef.current.slots[i] ?? { x: 0, y: 0, rotate: 0 }
        bodies[i] = {
          x: slot.x,
          y: slot.y,
          rotate: slot.rotate,
          scale: 1,
          vx: 0,
          vy: 0,
          vr: 0,
          vs: 0,
        }
      }
      return bodies[i]
    }

    const step = (
      value: number,
      velocity: number,
      target: number,
      stiffness: number,
      damping: number,
      dt: number,
    ): [number, number] => {
      const next =
        velocity + ((target - value) * stiffness - velocity * damping) * dt
      return [value + next * dt, next]
    }

    const applyTransform = (el: HTMLDivElement, body: Body) => {
      el.style.transform = `translate(-50%, -50%) translate3d(${body.x.toFixed(2)}px, ${body.y.toFixed(2)}px, 0) rotate(${body.rotate.toFixed(3)}deg) scale(${body.scale.toFixed(4)})`
    }

    const frame = (now: number) => {
      raf = 0
      if (!alive) return
      const s = settingsRef.current
      const dt = Math.min(1 / 30, Math.max(1 / 240, (now - last) / 1000))
      last = now

      const hovered = state.hovered
      const moveStiffness = 220
      const moveDamping = 2 * 0.78 * Math.sqrt(moveStiffness)
      const substeps = Math.ceil(dt / (1 / 240))
      const h = dt / substeps
      let moving = 0

      for (let i = 0; i < s.slots.length; i++) {
        const el = cardRefs.current[i]
        if (!el) continue
        const card = ensureBody(i)
        const slot = s.slots[i]

        let targetX = slot.x
        let targetY = slot.y
        let targetRotate = slot.rotate
        let targetScale = 1

        if (hovered >= 0) {
          if (i === hovered) {
            targetY = slot.y - 6
            targetRotate = 0
            targetScale = 1.04
          } else {
            targetX = slot.x + Math.sign(i - hovered) * 14
          }
        } else if (s.parentHovered) {
          targetX = slot.x * 1.12
          targetY = slot.y - 2
        }

        if (reduce) {
          card.x = slot.x
          card.y = slot.y
          card.rotate = slot.rotate
          card.scale = 1
          card.vx = 0
          card.vy = 0
          card.vr = 0
          card.vs = 0
        } else {
          for (let k = 0; k < substeps; k++) {
            ;[card.x, card.vx] = step(
              card.x,
              card.vx,
              targetX,
              moveStiffness,
              moveDamping,
              h,
            )
            ;[card.y, card.vy] = step(
              card.y,
              card.vy,
              targetY,
              moveStiffness,
              moveDamping,
              h,
            )
            ;[card.rotate, card.vr] = step(
              card.rotate,
              card.vr,
              targetRotate,
              moveStiffness,
              moveDamping,
              h,
            )
            ;[card.scale, card.vs] = step(
              card.scale,
              card.vs,
              targetScale,
              moveStiffness,
              moveDamping,
              h,
            )
          }

          moving +=
            Math.abs(card.vx) +
            Math.abs(card.vy) +
            Math.abs(card.vr) +
            Math.abs(card.vs) * 100 +
            Math.abs(targetX - card.x) +
            Math.abs(targetY - card.y) +
            Math.abs(targetRotate - card.rotate) +
            Math.abs(targetScale - card.scale) * 100
        }

        applyTransform(el, card)
      }

      if (state.layer !== hovered) {
        state.layer = hovered
        cardRefs.current.forEach((el, i) => {
          if (!el) return
          el.style.zIndex =
            i === hovered ? String(s.slots.length + 1) : String(i + 1)
          el.toggleAttribute('data-active', i === hovered)
        })
      }

      if (!reduce && moving > 0.05) {
        raf = requestAnimationFrame(frame)
      }
    }

    const wake = () => {
      if (raf || !alive) return
      last = performance.now()
      raf = requestAnimationFrame(frame)
    }
    wakeRef.current = wake

    const pick = (event: PointerEvent): number => {
      if (reduce) return -1
      const s = settingsRef.current
      const rect = root.getBoundingClientRect()
      const px = event.clientX - rect.left - rect.width / 2
      const py = event.clientY - rect.top - rect.height / 2
      let best = -1
      let distance = Infinity
      s.slots.forEach((slot, i) => {
        const gap = Math.abs(px - slot.x)
        if (gap < distance) {
          distance = gap
          best = i
        }
      })
      if (best < 0) return -1
      const slot = s.slots[best]
      const halfW = s.cardWidth / 2
      const halfH = (s.cardWidth * 1.5) / 2
      if (Math.abs(py - slot.y) > halfH + 10 || distance > halfW + 10) return -1
      return best
    }

    const onMove = (event: PointerEvent) => {
      if (event.pointerType !== 'mouse') return
      const next = pick(event)
      if (next !== state.hovered) {
        state.hovered = next
        wake()
      }
    }

    const onLeave = () => {
      if (state.hovered !== -1) {
        state.hovered = -1
        wake()
      }
    }

    root.addEventListener('pointermove', onMove)
    root.addEventListener('pointerleave', onLeave)
    wake()

    return () => {
      alive = false
      cancelAnimationFrame(raf)
      wakeRef.current = null
      root.removeEventListener('pointermove', onMove)
      root.removeEventListener('pointerleave', onLeave)
    }
  }, [items.length])

  useEffect(() => {
    wakeRef.current?.()
  }, [parentHovered, items.length])

  return (
    <div
      ref={rootRef}
      aria-hidden="true"
      className={`poster-fan ${className}`}
      style={{ '--poster-fan-width': `${cardWidth}px` } as React.CSSProperties}
    >
      {items.map((path, i) => {
        const slot = slots[i] ?? { x: 0, y: 0, rotate: 0 }
        return (
          <div
            key={`${path}-${i}`}
            ref={(el) => {
              cardRefs.current[i] = el
            }}
            className="poster-fan__card"
            style={{
              zIndex: i + 1,
              transform: `translate(-50%, -50%) translate3d(${slot.x}px, ${slot.y}px, 0) rotate(${slot.rotate}deg)`,
            }}
          >
            <img
              src={`${TMDB_IMAGE_BASE}/w342${path}`}
              alt=""
              loading="lazy"
              draggable={false}
            />
          </div>
        )
      })}
    </div>
  )
}
