import type {
  ListCreate,
  ListDetail,
  ListSummary,
  ListUpdate,
  MyListMembership,
  PageParams,
} from '../types.ts'
import { api, cleanParams } from './client.ts'

export async function getUserLists(username: string): Promise<ListSummary[]> {
  const response = await api.get<ListSummary[]>(
    `/users/${encodeURIComponent(username)}/lists`,
  )
  return response.data
}

export async function getListDetail(
  id: number,
  params: PageParams = {},
): Promise<ListDetail> {
  const response = await api.get<ListDetail>(`/lists/${id}`, {
    params: cleanParams(params),
  })
  return response.data
}

export async function createList(body: ListCreate): Promise<ListSummary> {
  const payload: ListCreate = {
    name: body.name.trim(),
    description: body.description?.trim() ? body.description.trim() : null,
    visibility: body.visibility,
  }
  const response = await api.post<ListSummary>('/lists', payload)
  return response.data
}

export async function updateList(
  id: number,
  body: ListUpdate,
): Promise<ListSummary> {
  const payload: ListUpdate = {}
  if (body.name !== undefined) payload.name = body.name.trim()
  if (body.description !== undefined) {
    payload.description = body.description?.trim() ? body.description.trim() : null
  }
  if (body.visibility !== undefined) payload.visibility = body.visibility
  const response = await api.patch<ListSummary>(`/lists/${id}`, payload)
  return response.data
}

export async function deleteList(id: number): Promise<void> {
  await api.delete(`/lists/${id}`)
}

export async function addMovieToList(
  listId: number,
  movieId: number,
): Promise<void> {
  await api.post(`/lists/${listId}/items`, { movie_id: movieId })
}

export async function removeMovieFromList(
  listId: number,
  movieId: number,
): Promise<void> {
  await api.delete(`/lists/${listId}/items/${movieId}`)
}

export async function getMyListsForMovie(
  movieId: number,
): Promise<MyListMembership[]> {
  const response = await api.get<MyListMembership[]>(
    `/movies/${movieId}/my-lists`,
  )
  return response.data
}
