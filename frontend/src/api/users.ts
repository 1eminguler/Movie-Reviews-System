import type {
  PageParams,
  Paginated,
  ProfileUpdate,
  PublicUser,
  ReviewWithMovie,
  User,
} from '../types.ts'
import { api, cleanParams } from './client.ts'

export async function getUserProfile(username: string): Promise<PublicUser> {
  const response = await api.get<PublicUser>(
    `/users/${encodeURIComponent(username)}`,
  )
  return response.data
}

export async function getUserReviews(
  username: string,
  params: PageParams = {},
): Promise<Paginated<ReviewWithMovie>> {
  const response = await api.get<Paginated<ReviewWithMovie>>(
    `/users/${encodeURIComponent(username)}/reviews`,
    { params: cleanParams(params) },
  )
  return response.data
}

export async function updateProfile(body: ProfileUpdate): Promise<User> {
  const payload: ProfileUpdate = {}
  if (body.username !== undefined) payload.username = body.username
  if (body.display_name !== undefined) {
    const trimmed = body.display_name?.trim() ?? ''
    payload.display_name = trimmed ? trimmed : null
  }
  if (body.bio !== undefined) {
    const trimmed = body.bio?.trim() ?? ''
    payload.bio = trimmed ? trimmed : null
  }
  const response = await api.patch<User>('/users/me', payload)
  return response.data
}

export async function uploadAvatar(
  file: Blob,
  filename = 'avatar.webp',
): Promise<User> {
  const formData = new FormData()
  formData.append('file', file, filename)
  const response = await api.put<User>('/users/me/avatar', formData)
  return response.data
}

export async function deleteAvatar(): Promise<void> {
  await api.delete('/users/me/avatar')
}
