import type { Movie, Review, ReviewWithMovie, User } from '../types.ts'

export type DemoUser = User & { password: string }

export interface SeedProfile {
  id: number
  username: string
  display_name: null
  bio: null
  avatar_url: null
  created_at: string
}

const THIRTY_DAYS_MS = 30 * 24 * 60 * 60 * 1000

// Örnek yorumlardaki yazarlardan salt-okunur profil kayıtları oluşturur
export function buildSeedProfiles(
  reviews: Review[],
  demoUsers: DemoUser[],
): SeedProfile[] {
  const demoIds = new Set(demoUsers.map((u) => u.id))
  const byId = new Map<number, { username: string; earliest: number }>()

  for (const review of reviews) {
    if (demoIds.has(review.user_id)) continue
    const ts = Date.parse(review.created_at)
    const existing = byId.get(review.user_id)
    if (!existing) {
      byId.set(review.user_id, {
        username: review.username,
        earliest: Number.isFinite(ts) ? ts : Date.now(),
      })
    } else if (Number.isFinite(ts) && ts < existing.earliest) {
      existing.earliest = ts
    }
  }

  return Array.from(byId.entries()).map(([id, info]) => ({
    id,
    username: info.username,
    display_name: null,
    bio: null,
    avatar_url: null,
    created_at: new Date(info.earliest - THIRTY_DAYS_MS).toISOString(),
  }))
}

export function toReviewWithMovie(
  review: Review,
  movieMap: Map<number, Movie>,
): ReviewWithMovie {
  const movie = movieMap.get(review.movie_id)
  return {
    ...review,
    movie_title: movie?.title ?? `Film #${review.movie_id}`,
    movie_poster_path: movie?.poster_path ?? null,
    movie_release_date: movie?.release_date ?? null,
  }
}

export function arrayBufferToDataUrl(
  buffer: ArrayBuffer,
  mimeType: string,
): string {
  const bytes = new Uint8Array(buffer)
  const chunkSize = 8192
  let binary = ''
  for (let i = 0; i < bytes.length; i += chunkSize) {
    const chunk = bytes.subarray(i, i + chunkSize)
    binary += String.fromCharCode(...chunk)
  }
  return `data:${mimeType};base64,${btoa(binary)}`
}

export function safeDecodeParam(value: string | readonly string[] | undefined): string {
  const raw = Array.isArray(value) ? value[0] : (value ?? '')
  try {
    return decodeURIComponent(raw)
  } catch {
    return raw
  }
}
