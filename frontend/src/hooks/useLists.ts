import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { getErrorStatus } from '../api/errors.ts'
import {
  addMovieToList,
  createList,
  deleteList,
  getListDetail,
  getMyListsForMovie,
  getUserLists,
  removeMovieFromList,
  updateList,
} from '../api/lists.ts'
import { queryKeys } from '../api/queryKeys.ts'
import type { ListCreate, ListUpdate, PageParams } from '../types.ts'

export function useUserLists(username: string | undefined) {
  const clean = username?.trim() ?? ''
  return useQuery({
    queryKey: queryKeys.lists.ofUser(clean),
    queryFn: () => getUserLists(clean),
    enabled: Boolean(clean),
    retry: (count, err) => getErrorStatus(err) !== 404 && count < 1,
  })
}

export function useListDetail(id: number, params: PageParams = {}) {
  return useQuery({
    queryKey: queryKeys.lists.detail(id, params),
    queryFn: () => getListDetail(id, params),
    enabled: Number.isInteger(id) && id > 0,
    retry: (count, err) => getErrorStatus(err) !== 404 && count < 1,
  })
}

export function useMyListsForMovie(movieId: number, enabled = true) {
  return useQuery({
    queryKey: queryKeys.lists.myForMovie(movieId),
    queryFn: () => getMyListsForMovie(movieId),
    enabled: enabled && Number.isInteger(movieId) && movieId > 0,
  })
}

export function useCreateList(ownerUsername?: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: ListCreate) => createList(body),
    onSuccess: () => {
      if (ownerUsername) {
        queryClient.invalidateQueries({
          queryKey: queryKeys.lists.ofUser(ownerUsername),
        })
      }
      queryClient.invalidateQueries({ queryKey: queryKeys.lists.all })
      queryClient.invalidateQueries({ queryKey: queryKeys.lists.myForMovieAll })
      queryClient.invalidateQueries({ queryKey: queryKeys.users.all })
    },
  })
}

export function useUpdateList(listId: number, ownerUsername?: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: ListUpdate) => updateList(listId, body),
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.lists.detailAll(listId),
      })
      if (ownerUsername) {
        queryClient.invalidateQueries({
          queryKey: queryKeys.lists.ofUser(ownerUsername),
        })
      }
      queryClient.invalidateQueries({ queryKey: queryKeys.lists.all })
      queryClient.invalidateQueries({ queryKey: queryKeys.lists.myForMovieAll })
      queryClient.invalidateQueries({ queryKey: queryKeys.users.all })
    },
  })
}

export function useDeleteList(ownerUsername?: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (listId: number) => deleteList(listId),
    onSuccess: (_data, listId) => {
      // Silinen listenin detayı yenilenmez: sayfa hâlâ açıkken yeniden çekilirse 404 alınır.
      // Önbellekteki kopya sayfadan çıkılınca etkisiz kalır ve süresi dolunca atılır.
      const deletedDetail = queryKeys.lists.detailAll(listId)
      if (ownerUsername) {
        queryClient.invalidateQueries({
          queryKey: queryKeys.lists.ofUser(ownerUsername),
        })
      }
      queryClient.invalidateQueries({
        queryKey: queryKeys.lists.all,
        predicate: (query) =>
          !deletedDetail.every((part, i) => query.queryKey[i] === part),
      })
      queryClient.invalidateQueries({ queryKey: queryKeys.lists.myForMovieAll })
      queryClient.invalidateQueries({ queryKey: queryKeys.users.all })
    },
  })
}

export function useAddMovieToList(ownerUsername?: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ listId, movieId }: { listId: number; movieId: number }) =>
      addMovieToList(listId, movieId),
    onSuccess: (_data, { listId, movieId }) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.lists.detailAll(listId),
      })
      if (ownerUsername) {
        queryClient.invalidateQueries({
          queryKey: queryKeys.lists.ofUser(ownerUsername),
        })
      }
      queryClient.invalidateQueries({ queryKey: queryKeys.lists.all })
      queryClient.invalidateQueries({
        queryKey: queryKeys.lists.myForMovie(movieId),
      })
    },
  })
}

export function useRemoveMovieFromList(ownerUsername?: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ listId, movieId }: { listId: number; movieId: number }) =>
      removeMovieFromList(listId, movieId),
    onSuccess: (_data, { listId, movieId }) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.lists.detailAll(listId),
      })
      if (ownerUsername) {
        queryClient.invalidateQueries({
          queryKey: queryKeys.lists.ofUser(ownerUsername),
        })
      }
      queryClient.invalidateQueries({ queryKey: queryKeys.lists.all })
      queryClient.invalidateQueries({
        queryKey: queryKeys.lists.myForMovie(movieId),
      })
    },
  })
}
