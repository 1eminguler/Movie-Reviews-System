import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { getErrorMessage } from '../../api/errors.ts'
import { queryKeys } from '../../api/queryKeys.ts'
import { returnStateFor } from '../../auth/returnPath.ts'
import { useAuth } from '../../auth/useAuth.ts'
import {
  useAddMovieToList,
  useMyListsForMovie,
  useRemoveMovieFromList,
} from '../../hooks/useLists.ts'
import type { ListSummary, MyListMembership } from '../../types.ts'
import CreateListDialog from './CreateListDialog.tsx'
import LockIcon from './LockIcon.tsx'

function BookmarkIcon({ filled }: { filled?: boolean }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill={filled ? 'currentColor' : 'none'}
      stroke="currentColor"
      strokeWidth="1.75"
      className="h-4 w-4 shrink-0"
      aria-hidden="true"
    >
      <path
        strokeLinecap="round"
        strokeLinejoin="round"
        d="M6.75 4.5h10.5a1.5 1.5 0 0 1 1.5 1.5v14.25l-6.75-4.5-6.75 4.5V6a1.5 1.5 0 0 1 1.5-1.5Z"
      />
    </svg>
  )
}

export default function AddToListMenu({ movieId }: { movieId: number }) {
  const { isAuthenticated, user } = useAuth()
  const location = useLocation()
  const queryClient = useQueryClient()

  const [open, setOpen] = useState(false)
  const [createOpen, setCreateOpen] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  // Tıklanan kutunun yeni durumu hemen yerel state'e yazılır; sorgu önbelleğinin bildirimi bir sonraki
  // tikte geldiği için kontrollü checkbox aksi halde bir an eski değerine dönüyordu
  const [overrides, setOverrides] = useState<Record<number, boolean>>({})

  const containerRef = useRef<HTMLDivElement>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)

  const myListsQuery = useMyListsForMovie(movieId, isAuthenticated)
  const addMutation = useAddMovieToList(user?.username)
  const removeMutation = useRemoveMovieFromList(user?.username)

  const lists = (myListsQuery.data ?? []).map((l) =>
    l.id in overrides ? { ...l, contains: overrides[l.id] } : l,
  )
  const savedCount = lists.filter((l) => l.contains).length

  const closeMenu = (restoreFocus = false) => {
    setOpen(false)
    setActionError(null)
    if (restoreFocus) {
      window.setTimeout(() => triggerRef.current?.focus(), 0)
    }
  }

  useEffect(() => {
    if (!open) return undefined

    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !createOpen) {
        e.stopPropagation()
        closeMenu(true)
      }
    }

    const onPointerDown = (e: MouseEvent) => {
      if (createOpen) return
      const target = e.target as Node | null
      if (containerRef.current && target && !containerRef.current.contains(target)) {
        closeMenu(false)
      }
    }

    document.addEventListener('keydown', onKey)
    document.addEventListener('mousedown', onPointerDown)
    return () => {
      document.removeEventListener('keydown', onKey)
      document.removeEventListener('mousedown', onPointerDown)
    }
  }, [open, createOpen])

  if (!isAuthenticated) {
    return (
      <Link
        to="/login"
        state={returnStateFor(location)}
        className="btn btn-ghost"
      >
        <BookmarkIcon />
        <span>Sign in to save</span>
      </Link>
    )
  }

  const handleToggle = async (item: MyListMembership) => {
    setActionError(null)
    const key = queryKeys.lists.myForMovie(movieId)
    const previous = queryClient.getQueryData<MyListMembership[]>(key)
    const nextContains = !item.contains
    setOverrides((curr) => ({ ...curr, [item.id]: nextContains }))

    queryClient.setQueryData<MyListMembership[]>(key, (curr) =>
      curr?.map((l) => (l.id === item.id ? { ...l, contains: nextContains } : l)),
    )

    try {
      if (nextContains) {
        await addMutation.mutateAsync({ listId: item.id, movieId })
      } else {
        await removeMutation.mutateAsync({ listId: item.id, movieId })
      }
    } catch (err) {
      queryClient.setQueryData(key, previous)
      setActionError(getErrorMessage(err))
    } finally {
      setOverrides((curr) => {
        const next = { ...curr }
        delete next[item.id]
        return next
      })
    }
  }

  const handleCreatedList = async (created: ListSummary) => {
    await addMutation.mutateAsync({ listId: created.id, movieId })
  }

  const buttonText =
    savedCount > 0
      ? `In ${savedCount} ${savedCount === 1 ? 'list' : 'lists'}`
      : 'Add to list'

  const ariaLabel =
    savedCount > 0
      ? `In ${savedCount} ${savedCount === 1 ? 'list' : 'lists'}, manage film lists`
      : 'Add to list'

  return (
    <>
      <div ref={containerRef} className="relative">
        <button
          ref={triggerRef}
          type="button"
          onClick={() => {
            setActionError(null)
            setOpen((prev) => !prev)
          }}
          aria-expanded={open}
          aria-haspopup="dialog"
          aria-label={ariaLabel}
          className="btn btn-ghost"
        >
          <BookmarkIcon filled={savedCount > 0} />
          <span>{buttonText}</span>
        </button>

        {open && (
          <>
            <div
              className="fixed inset-0 z-40 bg-black/55 sm:hidden"
              onClick={() => closeMenu(true)}
              aria-hidden="true"
            />
            <div
              role="dialog"
              aria-label="Save to a list"
              className="fixed inset-x-0 bottom-0 z-50 rounded-t-2xl border-t border-line bg-panel p-4 shadow-2xl sm:absolute sm:inset-x-auto sm:bottom-full sm:left-0 sm:top-auto sm:mb-2 sm:w-72 sm:rounded-2xl sm:border"
            >
              <div className="mb-2 flex items-center justify-between px-2">
                <span className="text-[13px] font-medium text-mute">
                  Save to list
                </span>
                <button
                  type="button"
                  onClick={() => closeMenu(true)}
                  aria-label="Close list menu"
                  className="inline-flex h-11 w-11 cursor-pointer items-center justify-center rounded-full text-mute hover:text-ink sm:hidden"
                >
                  <svg
                    viewBox="0 0 24 24"
                    className="h-5 w-5"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.75"
                    aria-hidden="true"
                  >
                    <path strokeLinecap="round" d="M6 18 18 6M6 6l12 12" />
                  </svg>
                </button>
              </div>

              {myListsQuery.isPending ? (
                <p className="px-2 py-3 text-[14px] text-mute">
                  Loading lists…
                </p>
              ) : myListsQuery.isError ? (
                <p role="alert" className="px-2 py-3 text-[13px] text-neg">
                  {getErrorMessage(myListsQuery.error)}
                </p>
              ) : (
                <ul className="max-h-64 space-y-1 overflow-y-auto">
                  {lists.map((item) => (
                    <li key={item.id}>
                      <label className="flex min-h-[44px] cursor-pointer items-center gap-3 rounded-xl px-2.5 py-2 text-[14px] text-ink transition-colors hover:bg-raised">
                        <input
                          type="checkbox"
                          checked={item.contains}
                          onChange={() => handleToggle(item)}
                          className="h-4 w-4 shrink-0 accent-[var(--color-accent)]"
                        />
                        <span className="min-w-0 flex-1 truncate">
                          {item.name}
                        </span>
                        {item.visibility === 'private' && (
                          <LockIcon
                            ariaLabel="Private"
                            className="text-mute"
                          />
                        )}
                      </label>
                    </li>
                  ))}
                </ul>
              )}

              {actionError && (
                <p role="alert" className="mt-2 px-2 text-[13px] text-neg">
                  {actionError}
                </p>
              )}

              <div className="mt-2 border-t border-line pt-2">
                <button
                  type="button"
                  onClick={() => {
                    setOpen(false)
                    setCreateOpen(true)
                  }}
                  className="flex min-h-[44px] w-full cursor-pointer items-center gap-2.5 rounded-xl px-2.5 text-[14px] font-medium text-ink transition-colors hover:bg-raised"
                >
                  <svg
                    viewBox="0 0 16 16"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.6"
                    className="h-4 w-4"
                    aria-hidden="true"
                  >
                    <path strokeLinecap="round" d="M8 3.5v9M3.5 8h9" />
                  </svg>
                  <span>New list</span>
                </button>
              </div>
            </div>
          </>
        )}
      </div>

      <CreateListDialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={handleCreatedList}
        ownerUsername={user?.username}
      />
    </>
  )
}
