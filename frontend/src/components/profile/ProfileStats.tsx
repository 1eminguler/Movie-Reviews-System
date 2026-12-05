import Counter from '../bits/Counter.tsx'

interface ProfileStatsProps {
  reviewCount: number
  listCount: number
  avgRating: number | null
  isOwner: boolean
}

export default function ProfileStats({
  reviewCount,
  listCount,
  avgRating,
  isOwner,
}: ProfileStatsProps) {
  return (
    <section
      aria-label="Profile statistics"
      className="page-gutter pb-6"
    >
      <div className="flex items-stretch border-b border-line pb-8">
        <div className="pr-5 sm:pr-10">
          <span className="font-display block text-[36px] leading-none tabular-nums text-ink sm:text-[48px]">
            <Counter value={reviewCount} fontSize="1em" />
          </span>
          <span className="mt-2 block text-[13px] text-mute">Reviews</span>
        </div>

        <div className="border-l border-line px-5 sm:px-10">
          <span className="font-display block text-[36px] leading-none tabular-nums text-ink sm:text-[48px]">
            <Counter value={listCount} fontSize="1em" />
          </span>
          <span className="mt-2 block text-[13px] text-mute">
            {isOwner ? 'Lists' : 'Public lists'}
          </span>
        </div>

        <div className="border-l border-line pl-5 sm:pl-10">
          <span className="font-display block text-[36px] leading-none tabular-nums text-ink sm:text-[48px]">
            {avgRating !== null ? (
              <Counter value={avgRating} decimals={1} fontSize="1em" />
            ) : (
              '–'
            )}
          </span>
          <span className="mt-2 block text-[13px] text-mute">
            Average rating
          </span>
        </div>
      </div>
    </section>
  )
}
