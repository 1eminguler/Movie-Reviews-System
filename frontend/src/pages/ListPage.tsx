import { useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { getErrorMessage, getErrorStatus } from '../api/errors.ts'
import { useAuth } from '../auth/useAuth.ts'
import ConfirmDialog from '../components/lists/ConfirmDialog.tsx'
import ListEditPanel from '../components/lists/ListEditPanel.tsx'
import LockIcon from '../components/lists/LockIcon.tsx'
import { FadeUp, RiseWords } from '../components/motion/Reveal.tsx'
import MovieCard from '../components/movies/MovieCard.tsx'
import EmptyState from '../components/ui/EmptyState.tsx'
import ErrorState from '../components/ui/ErrorState.tsx'
import Pagination from '../components/ui/Pagination.tsx'
import Skeleton from '../components/ui/Skeleton.tsx'
import {
  useDeleteList,
  useListDetail,
  useRemoveMovieFromList,
} from '../hooks/useLists.ts'

const PAGE_SIZE = 24

function ListNotFoundState() {
  return (
    <div className="page-gutter space-y-6 pb-16 pt-16 md:pt-24">
      <h1 className="font-display text-[clamp(44px,6vw,88px)] leading-none text-ink">
        List not found
      </h1>
      <p className="max-w-[54ch] text-[15px] text-mute">
        This list does not exist or is set to private.
      </p>
      <div>
        <Link to="/movies" className="btn btn-light">
          Browse movies
        </Link>
      </div>
    </div>
  )
}

export default function ListPage() {
  const { id } = useParams<{ id: string }>()
  const listId = Number(id)
  const isValidId = Number.isInteger(listId) && listId > 0

  const [searchParams, setSearchParams] = useSearchParams()
  const page = Math.max(1, Number(searchParams.get('page') ?? 1) || 1)

  const navigate = useNavigate()
  const { user } = useAuth()

  const [isEditing, setIsEditing] = useState(false)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [deleteError, setDeleteError] = useState<string | null>(null)
  const [removeError, setRemoveError] = useState<string | null>(null)

  const detailQuery = useListDetail(listId, { page, page_size: PAGE_SIZE })
  const deleteMutation = useDeleteList(user?.username)
  const removeMutation = useRemoveMovieFromList(user?.username)

  if (!isValidId) {
    return <ListNotFoundState />
  }

  if (detailQuery.isError) {
    if (getErrorStatus(detailQuery.error) === 404) {
      return <ListNotFoundState />
    }
    return (
      <div className="page-gutter space-y-6 pb-16 pt-16 md:pt-24">
        <ErrorState
          error={detailQuery.error}
          onRetry={() => detailQuery.refetch()}
          title="Could not load list"
        />
        <div>
          <Link to="/movies" className="btn btn-ghost">
            Browse movies
          </Link>
        </div>
      </div>
    )
  }

  if (detailQuery.isPending) {
    return (
      <div className="page-gutter space-y-12 pb-16 pt-10 md:pt-16">
        <div className="space-y-4 border-b border-line pb-10">
          <Skeleton variant="text" className="h-4 w-56" />
          <Skeleton variant="text" className="h-16 w-2/3 max-w-[600px]" />
          <Skeleton variant="text" className="h-5 w-1/2 max-w-[460px]" />
        </div>
        <div className="grid grid-cols-2 gap-x-5 gap-y-9 sm:grid-cols-[repeat(auto-fill,minmax(180px,1fr))]">
          {Array.from({ length: 8 }).map((_, i) => (
            <div key={i} className="space-y-3">
              <Skeleton variant="poster" />
              <Skeleton variant="text" className="w-3/4" />
            </div>
          ))}
        </div>
      </div>
    )
  }

  const list = detailQuery.data
  const isOwner = Boolean(
    user && user.username.toLowerCase() === list.owner_username.toLowerCase(),
  )
  const movies = list.items.items
  const total = list.items.total
  const filmWord = list.item_count === 1 ? 'film' : 'films'

  const handlePageChange = (nextPage: number) => {
    const next = new URLSearchParams(searchParams)
    if (nextPage <= 1) next.delete('page')
    else next.set('page', String(nextPage))
    setSearchParams(next)
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    window.scrollTo({ top: 0, behavior: reduce ? 'auto' : 'smooth' })
  }

  const handleDelete = async () => {
    setDeleteError(null)
    try {
      await deleteMutation.mutateAsync(list.id)
      setConfirmOpen(false)
      navigate('/profile?tab=lists')
    } catch (err) {
      setDeleteError(getErrorMessage(err))
    }
  }

  const handleRemoveMovie = async (movieId: number) => {
    setRemoveError(null)
    try {
      await removeMutation.mutateAsync({ listId: list.id, movieId })
    } catch (err) {
      setRemoveError(getErrorMessage(err))
    }
  }

  return (
    <div className="page-gutter space-y-12 pb-16 pt-10 md:pt-16">
      <header className="border-b border-line pb-10">
        <div className="flex flex-col gap-6 lg:flex-row lg:items-start lg:justify-between">
          <div className="min-w-0 space-y-4 lg:flex-1">
            <FadeUp className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[14px] text-mute">
              <span>
                List by{' '}
                <Link
                  to={`/u/${encodeURIComponent(list.owner_username)}`}
                  className="text-ink underline-offset-4 hover:underline"
                >
                  @{list.owner_username}
                </Link>
              </span>
              <span aria-hidden="true">·</span>
              <span className="inline-flex items-center gap-1.5">
                {list.visibility === 'private' && <LockIcon />}
                <span>{list.visibility === 'private' ? 'Private' : 'Public'}</span>
              </span>
              <span aria-hidden="true">·</span>
              <span>
                {list.item_count} {filmWord}
              </span>
            </FadeUp>

            <h1 className="font-display text-[clamp(44px,7vw,112px)] leading-[0.92] text-ink [overflow-wrap:break-word] [hyphens:auto]">
              <RiseWords text={list.name} />
            </h1>

            {list.description && (
              <FadeUp delay={0.18}>
                <p className="max-w-[60ch] text-[16px] leading-relaxed text-mute">
                  {list.description}
                </p>
              </FadeUp>
            )}
          </div>

          {isOwner && (
            <div className="flex shrink-0 flex-wrap items-center gap-2.5">
              <button
                type="button"
                onClick={() => setIsEditing((prev) => !prev)}
                className="btn btn-ghost btn-sm min-h-[44px]"
              >
                {isEditing ? 'Close edit' : 'Edit list'}
              </button>
              {list.kind === 'custom' && (
                <button
                  type="button"
                  onClick={() => {
                    setDeleteError(null)
                    setConfirmOpen(true)
                  }}
                  className="btn btn-ghost btn-sm min-h-[44px] hover:text-neg"
                >
                  Delete list
                </button>
              )}
            </div>
          )}
        </div>

        {isOwner && isEditing && (
          <ListEditPanel list={list} onDone={() => setIsEditing(false)} />
        )}
      </header>

      <section aria-label="Films in this list" className="space-y-6">
        {removeError && (
          <p role="alert" className="text-[14px] text-neg">
            {removeError}
          </p>
        )}

        {movies.length === 0 ? (
          <EmptyState
            title="This list is empty."
            description={
              isOwner ? 'Add films from any film page.' : undefined
            }
            action={
              isOwner ? (
                <Link to="/movies" className="btn btn-primary">
                  Browse films
                </Link>
              ) : undefined
            }
          />
        ) : (
          <>
            <div className="grid grid-cols-2 gap-x-5 gap-y-9 sm:grid-cols-[repeat(auto-fill,minmax(180px,1fr))]">
              {movies.map((movie) => (
                <div key={movie.id} className="group relative">
                  <MovieCard movie={movie} />
                  {isOwner && (
                    <button
                      type="button"
                      onClick={() => handleRemoveMovie(movie.id)}
                      disabled={removeMutation.isPending}
                      aria-label={`Remove ${movie.title} from ${list.name}`}
                      className="absolute right-2 top-2 z-10 inline-flex h-11 w-11 cursor-pointer items-center justify-center rounded-full border border-white/15 bg-night/85 text-ink backdrop-blur-sm transition-opacity duration-150 focus-visible:opacity-100 [@media(hover:hover)_and_(pointer:fine)]:opacity-0 [@media(hover:hover)_and_(pointer:fine)]:group-hover:opacity-100 hover:border-ink hover:bg-night"
                    >
                      <svg
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="1.75"
                        className="h-4 w-4"
                        aria-hidden="true"
                      >
                        <path strokeLinecap="round" d="M6 18 18 6M6 6l12 12" />
                      </svg>
                    </button>
                  )}
                </div>
              ))}
            </div>

            <Pagination
              page={page}
              total={total}
              pageSize={PAGE_SIZE}
              onPageChange={handlePageChange}
              className="pt-8"
            />
          </>
        )}
      </section>

      <ConfirmDialog
        open={confirmOpen}
        title={`Delete ${list.name}?`}
        message={`Delete ${list.name}? This cannot be undone.`}
        confirmLabel="Delete list"
        cancelLabel="Cancel"
        isPending={deleteMutation.isPending}
        error={deleteError}
        onConfirm={handleDelete}
        onClose={() => setConfirmOpen(false)}
      />
    </div>
  )
}
