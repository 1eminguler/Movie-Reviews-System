import { useState } from 'react'
import { Link } from 'react-router-dom'
import type { ListSummary } from '../../types.ts'
import PosterFan from '../bits/PosterFan.tsx'
import LockIcon from './LockIcon.tsx'

function formatUpdatedDate(iso: string): string {
  try {
    return new Intl.DateTimeFormat('en-US', {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
    }).format(new Date(iso))
  } catch {
    return iso
  }
}

export default function ListCard({ list }: { list: ListSummary }) {
  const [hovered, setHovered] = useState(false)
  const filmWord = list.item_count === 1 ? 'film' : 'films'

  return (
    <article className="min-w-0">
      <Link
        to={`/lists/${list.id}`}
        onMouseEnter={() => setHovered(true)}
        onMouseLeave={() => setHovered(false)}
        className="list-card-link group block rounded-2xl"
      >
        <div className="list-card-cover relative flex h-[272px] w-full items-center justify-center overflow-hidden rounded-2xl border border-line bg-panel">
          {list.preview_posters.length > 0 ? (
            <PosterFan
              posters={list.preview_posters}
              parentHovered={hovered}
            />
          ) : (
            <div className="flex flex-col items-center gap-2.5 select-none">
              <span
                aria-hidden="true"
                className="aspect-[2/3] w-14 rounded-lg border border-line/90 bg-night/40"
              />
              <span className="text-[13px] text-mute">No films yet</span>
            </div>
          )}
        </div>

        <div className="mt-3.5 space-y-1">
          <div className="flex items-center gap-2">
            <h3 className="font-display line-clamp-1 text-[28px] leading-tight text-ink">
              {list.name}
            </h3>
            {list.visibility === 'private' && (
              <LockIcon
                ariaLabel="Private"
                className="text-mute"
              />
            )}
          </div>
          <p className="text-[13px] text-mute">
            {list.item_count} {filmWord} · Updated {formatUpdatedDate(list.updated_at)}
          </p>
        </div>
      </Link>
    </article>
  )
}
