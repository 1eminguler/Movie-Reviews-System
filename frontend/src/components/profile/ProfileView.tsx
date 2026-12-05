import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { getErrorStatus } from '../../api/errors.ts'
import { useAuth } from '../../auth/useAuth.ts'
import { useUserLists } from '../../hooks/useLists.ts'
import { useUserProfile, useUserReviews } from '../../hooks/useProfiles.ts'
import RubberSegment from '../bits/RubberSegment.tsx'
import CreateListDialog from '../lists/CreateListDialog.tsx'
import ListCard from '../lists/ListCard.tsx'
import EmptyState from '../ui/EmptyState.tsx'
import ErrorState from '../ui/ErrorState.tsx'
import Pagination from '../ui/Pagination.tsx'
import Skeleton from '../ui/Skeleton.tsx'
import ProfileHeader from './ProfileHeader.tsx'
import ProfileReviewRow from './ProfileReviewRow.tsx'
import ProfileStats from './ProfileStats.tsx'

const PAGE_SIZE = 10

function UserNotFoundState() {
  return (
    <div className="page-gutter space-y-6 pb-16 pt-16 md:pt-24">
      <h1 className="font-display text-[clamp(44px,6vw,88px)] leading-none text-ink">
        User not found
      </h1>
      <p className="max-w-[54ch] text-[15px] text-mute">
        No member matches that username.
      </p>
      <div>
        <Link to="/movies" className="btn btn-light">
          Browse movies
        </Link>
      </div>
    </div>
  )
}

function ProfileSkeleton() {
  return (
    <div className="pb-16">
      <div className="page-gutter pb-8 pt-10 md:pt-14">
        <div className="grid grid-cols-1 items-center gap-6 md:grid-cols-[auto_minmax(0,1fr)] md:gap-10">
          <Skeleton
            rounded="full"
            className="h-[clamp(120px,14vw,184px)] w-[clamp(120px,14vw,184px)]"
          />
          <div className="space-y-4">
            <Skeleton variant="text" className="h-14 w-64 max-w-full" />
            <Skeleton variant="text" className="h-4 w-48" />
          </div>
        </div>
      </div>

      <div className="page-gutter pb-6">
        <div className="flex gap-10 border-b border-line pb-8">
          <Skeleton className="h-16 w-20" />
          <Skeleton className="h-16 w-20" />
          <Skeleton className="h-16 w-24" />
        </div>
      </div>

      <div className="page-gutter max-w-[1100px] divide-y divide-line">
        {Array.from({ length: 3 }).map((_, i) => (
          <div
            key={i}
            className="grid grid-cols-[72px_minmax(0,1fr)] gap-6 py-6"
          >
            <Skeleton variant="poster" className="w-[72px]" />
            <div className="space-y-3">
              <Skeleton variant="text" className="h-6 w-1/3" />
              <Skeleton variant="text" className="h-4 w-1/4" />
              <Skeleton variant="text" className="h-12 w-full max-w-[70ch]" />
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

interface ProfileViewProps {
  username: string | undefined
}

export default function ProfileView({ username }: ProfileViewProps) {
  const { user } = useAuth()
  const [searchParams, setSearchParams] = useSearchParams()
  const [createOpen, setCreateOpen] = useState(false)

  const activeTab = searchParams.get('tab') === 'lists' ? 'lists' : 'reviews'
  const page = Math.max(1, Number(searchParams.get('page') ?? 1) || 1)

  const profileQuery = useUserProfile(username)
  const reviewsQuery = useUserReviews(username, { page, page_size: PAGE_SIZE })
  const allReviewsQuery = useUserReviews(username, { page: 1, page_size: 100 })
  const listsQuery = useUserLists(username)

  const isOwner = Boolean(
    user &&
      profileQuery.data &&
      user.username.toLowerCase() === profileQuery.data.username.toLowerCase(),
  )

  const avgRating = useMemo(() => {
    const items = allReviewsQuery.data?.items ?? []
    if (items.length === 0) return null
    const sum = items.reduce((acc, r) => acc + r.rating, 0)
    return Number((sum / items.length).toFixed(1))
  }, [allReviewsQuery.data])

  const handleTabChange = (nextTab: string) => {
    const next = new URLSearchParams(searchParams)
    next.delete('page')
    if (nextTab === 'lists') next.set('tab', 'lists')
    else next.delete('tab')
    setSearchParams(next)
  }

  const handlePageChange = (nextPage: number) => {
    const next = new URLSearchParams(searchParams)
    if (nextPage <= 1) next.delete('page')
    else next.set('page', String(nextPage))
    setSearchParams(next)
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    window.scrollTo({ top: 0, behavior: reduce ? 'auto' : 'smooth' })
  }

  if (profileQuery.isError) {
    if (getErrorStatus(profileQuery.error) === 404) {
      return <UserNotFoundState />
    }
    return (
      <div className="page-gutter space-y-6 pb-16 pt-16 md:pt-24">
        <ErrorState
          error={profileQuery.error}
          onRetry={() => profileQuery.refetch()}
          title="Could not load profile"
        />
      </div>
    )
  }

  if (profileQuery.isPending || !profileQuery.data) {
    return <ProfileSkeleton />
  }

  const profile = profileQuery.data
  const lists = listsQuery.data ?? []
  const listCount = isOwner
    ? (listsQuery.data?.length ?? profile.list_count)
    : profile.list_count

  return (
    <div className="pb-16">
      <ProfileHeader
        profile={profile}
        isOwner={isOwner}
        onNewList={() => setCreateOpen(true)}
      />

      <ProfileStats
        reviewCount={profile.review_count}
        listCount={listCount}
        avgRating={avgRating}
        isOwner={isOwner}
      />

      {/* Yapışkan sekme şeridi: filmler sayfasındaki tür şeridiyle aynı eriyen arka plan */}
      <div className="sticky top-[128px] z-20 bg-gradient-to-b from-night via-night/95 to-night/0 pb-6 pt-3 md:top-[72px]">
        <div className="page-gutter">
          <RubberSegment
            aria-label="Profile sections"
            items={[
              { value: 'reviews', label: 'Reviews' },
              { value: 'lists', label: 'Lists' },
            ]}
            value={activeTab}
            onChange={handleTabChange}
            trackColor="#141419"
            thumbColor="#f4efe6"
            textColor="#a19c93"
            activeTextColor="#0a0a0d"
            size="lg"
            equalSlots
            className="w-full sm:w-auto"
          />
        </div>
      </div>

      <div className="page-gutter pt-2">
        {activeTab === 'reviews' ? (
          <section aria-label="Reviews">
            {reviewsQuery.isError ? (
              <ErrorState
                error={reviewsQuery.error}
                onRetry={() => reviewsQuery.refetch()}
                title="Could not load reviews"
              />
            ) : reviewsQuery.isPending ? (
              <div className="divide-y divide-line">
                {Array.from({ length: 3 }).map((_, i) => (
                  <div
                    key={i}
                    className="grid grid-cols-[72px_minmax(0,1fr)] gap-6 py-6"
                  >
                    <Skeleton variant="poster" className="w-[72px]" />
                    <div className="space-y-3">
                      <Skeleton variant="text" className="h-6 w-1/3" />
                      <Skeleton variant="text" className="h-4 w-1/4" />
                      <Skeleton
                        variant="text"
                        className="h-12 w-full max-w-[70ch]"
                      />
                    </div>
                  </div>
                ))}
              </div>
            ) : reviewsQuery.data.items.length === 0 ? (
              isOwner ? (
                <EmptyState
                  title="You have not reviewed a film yet."
                  description="Rate and review films you have watched to build your archive."
                  action={
                    <Link to="/movies" className="btn btn-primary">
                      Browse films
                    </Link>
                  }
                />
              ) : (
                <EmptyState title="No reviews yet." />
              )
            ) : (
              <div>
                {/* Geniş ekranda yorumlar iki sütuna yayılır, sağ yarı boş kalmaz */}
                <div className="grid grid-cols-1 xl:grid-cols-2 xl:gap-x-14">
                  {reviewsQuery.data.items.map((review) => (
                    <ProfileReviewRow
                      key={review.id}
                      review={review}
                      isOwner={isOwner}
                    />
                  ))}
                </div>
                <Pagination
                  page={page}
                  total={reviewsQuery.data.total}
                  pageSize={PAGE_SIZE}
                  onPageChange={handlePageChange}
                  className="pt-8"
                />
              </div>
            )}
          </section>
        ) : (
          <section aria-label="Lists">
            {listsQuery.isError ? (
              <ErrorState
                error={listsQuery.error}
                onRetry={() => listsQuery.refetch()}
                title="Could not load lists"
              />
            ) : listsQuery.isPending ? (
              <div className="grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4">
                {Array.from({ length: 4 }).map((_, i) => (
                  <div key={i} className="space-y-3.5">
                    <Skeleton className="h-[208px] w-full" rounded="lg" />
                    <Skeleton variant="text" className="h-7 w-1/2" />
                    <Skeleton variant="text" className="h-4 w-1/3" />
                  </div>
                ))}
              </div>
            ) : !isOwner && lists.length === 0 ? (
              <EmptyState title="No public lists yet." />
            ) : (
              <div className="grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4">
                {lists.map((list) => (
                  <ListCard key={list.id} list={list} />
                ))}
                {isOwner && (
                  <button
                    type="button"
                    onClick={() => setCreateOpen(true)}
                    className="flex h-[208px] cursor-pointer flex-col items-center justify-center gap-3 rounded-2xl border border-dashed border-line bg-panel/40 text-mute transition-colors hover:border-ink/50 hover:text-ink"
                  >
                    <svg
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.6"
                      className="h-6 w-6"
                      aria-hidden="true"
                    >
                      <path strokeLinecap="round" d="M12 5v14M5 12h14" />
                    </svg>
                    <span className="text-[15px] font-medium">New list</span>
                  </button>
                )}
              </div>
            )}
          </section>
        )}
      </div>

      {isOwner && (
        <CreateListDialog
          open={createOpen}
          onClose={() => setCreateOpen(false)}
          ownerUsername={profile.username}
        />
      )}
    </div>
  )
}
