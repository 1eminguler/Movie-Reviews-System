import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { getErrorStatus } from '../api/errors.ts'
import { queryKeys } from '../api/queryKeys.ts'
import {
  deleteAvatar,
  getUserProfile,
  getUserReviews,
  updateProfile,
  uploadAvatar,
} from '../api/users.ts'
import type { PageParams, ProfileUpdate, Review } from '../types.ts'

const PENDING_REFETCH_MS = 3000
const PENDING_WINDOW_MS = 2 * 60 * 1000

function isFreshPending(review: Review): boolean {
  return (
    review.sentiment_status === 'pending' &&
    Date.now() - Date.parse(review.updated_at) < PENDING_WINDOW_MS
  )
}

function useRefreshSummaryWhenAnalyzed(reviews: Review[] | undefined) {
  const queryClient = useQueryClient()
  const trackedRef = useRef(new Set<number>())

  useEffect(() => {
    if (!reviews) return
    const stillPending = new Set<number>()
    for (const review of reviews) {
      if (isFreshPending(review)) {
        stillPending.add(review.id)
      } else if (trackedRef.current.has(review.id)) {
        queryClient.invalidateQueries({
          queryKey: queryKeys.sentimentSummary(review.movie_id),
        })
      }
    }
    trackedRef.current = stillPending
  }, [reviews, queryClient])
}

export function useUserProfile(username: string | undefined) {
  const clean = username?.trim() ?? ''
  return useQuery({
    queryKey: queryKeys.users.profile(clean),
    queryFn: () => getUserProfile(clean),
    enabled: Boolean(clean),
    retry: (count, err) => getErrorStatus(err) !== 404 && count < 1,
  })
}

export function useUserReviews(
  username: string | undefined,
  params: PageParams = {},
) {
  const clean = username?.trim() ?? ''
  const query = useQuery({
    queryKey: queryKeys.users.reviews(clean, params),
    queryFn: () => getUserReviews(clean, params),
    enabled: Boolean(clean),
    retry: (count, err) => getErrorStatus(err) !== 404 && count < 1,
    refetchInterval: (q) =>
      q.state.data?.items.some(isFreshPending) ? PENDING_REFETCH_MS : false,
  })
  useRefreshSummaryWhenAnalyzed(query.data?.items)
  return query
}

export function useUpdateProfile() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: ProfileUpdate) => updateProfile(body),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.me, updated)
      queryClient.invalidateQueries({ queryKey: queryKeys.me })
      queryClient.invalidateQueries({ queryKey: queryKeys.users.all })
      queryClient.invalidateQueries({ queryKey: queryKeys.lists.all })
      queryClient.invalidateQueries({ queryKey: ['reviews'] })
    },
  })
}

export function useUploadAvatar() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ file, filename }: { file: Blob; filename?: string }) =>
      uploadAvatar(file, filename),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.me, updated)
      queryClient.invalidateQueries({ queryKey: queryKeys.me })
      queryClient.invalidateQueries({ queryKey: queryKeys.users.all })
    },
  })
}

export function useDeleteAvatar() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => deleteAvatar(),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.me })
      queryClient.invalidateQueries({ queryKey: queryKeys.users.all })
    },
  })
}
