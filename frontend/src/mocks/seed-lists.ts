import type {
  ListKind,
  ListSummary,
  ListVisibility,
  Movie,
  Review,
} from '../types.ts'
import type { SeedProfile } from './profiles.ts'

export interface StoredList {
  id: number
  user_id: number
  name: string
  description: string | null
  kind: ListKind
  visibility: ListVisibility
  created_at: string
  updated_at: string
}

export interface StoredListItem {
  list_id: number
  movie_id: number
  added_at: string
}

const KIND_ORDER: Record<ListKind, number> = {
  watched: 0,
  watchlist: 1,
  custom: 2,
}

export function sortUserLists(lists: StoredList[]): StoredList[] {
  return [...lists].sort((a, b) => {
    const ka = KIND_ORDER[a.kind]
    const kb = KIND_ORDER[b.kind]
    if (ka !== kb) return ka - kb
    return b.updated_at.localeCompare(a.updated_at)
  })
}

export function buildListSummary(
  list: StoredList,
  allItems: StoredListItem[],
  movieMap: Map<number, Movie>,
): ListSummary {
  const items = allItems
    .filter((it) => it.list_id === list.id)
    .sort((a, b) => b.added_at.localeCompare(a.added_at))

  const previewPosters: string[] = []
  for (const item of items) {
    const poster = movieMap.get(item.movie_id)?.poster_path
    if (poster) {
      previewPosters.push(poster)
      if (previewPosters.length === 4) break
    }
  }

  return {
    id: list.id,
    name: list.name,
    description: list.description,
    kind: list.kind,
    visibility: list.visibility,
    item_count: items.length,
    updated_at: list.updated_at,
    preview_posters: previewPosters,
  }
}

export function createBuiltInListsForUser(
  userId: number,
  startId: number,
  nowIso: string,
): StoredList[] {
  return [
    {
      id: startId,
      user_id: userId,
      name: 'Watched',
      description: null,
      kind: 'watched',
      visibility: 'private',
      created_at: nowIso,
      updated_at: nowIso,
    },
    {
      id: startId + 1,
      user_id: userId,
      name: 'Watchlist',
      description: null,
      kind: 'watchlist',
      visibility: 'private',
      created_at: nowIso,
      updated_at: nowIso,
    },
  ]
}

function addItemsForMovies(
  listId: number,
  movieList: Movie[],
  baseMs: number,
): StoredListItem[] {
  return movieList.map((movie, idx) => ({
    list_id: listId,
    movie_id: movie.id,
    added_at: new Date(baseMs + idx * 60_000).toISOString(),
  }))
}

// Varsayılan demo kullanıcısı için başlangıç listeleri (değişiklik yapılmadıkça storage'a yazılmaz)
export function buildDefaultDemoLists(movies: Movie[]): {
  lists: StoredList[]
  items: StoredListItem[]
} {
  const byReviews = [...movies].sort((a, b) => b.review_count - a.review_count)
  const watchedMovies = byReviews.slice(0, 8)
  const watchlistMovies = byReviews.slice(8, 13)
  const nolanMovies = movies
    .filter((m) => m.director_names.includes('Christopher Nolan'))
    .slice(0, 8)
  const animationMovies = movies
    .filter((m) => m.genre_names.includes('Animation'))
    .slice(0, 8)
  const queueMovies = byReviews.slice(13, 18)

  const lists: StoredList[] = [
    {
      id: 101,
      user_id: 1,
      name: 'Watched',
      description: null,
      kind: 'watched',
      visibility: 'public',
      created_at: '2025-02-01T10:00:00.000Z',
      updated_at: '2025-03-18T18:00:00.000Z',
    },
    {
      id: 102,
      user_id: 1,
      name: 'Watchlist',
      description: null,
      kind: 'watchlist',
      visibility: 'private',
      created_at: '2025-02-01T10:00:00.000Z',
      updated_at: '2025-03-16T14:00:00.000Z',
    },
    {
      id: 103,
      user_id: 1,
      name: 'Christopher Nolan, ranked',
      description: 'Feature films directed by Christopher Nolan from the catalogue.',
      kind: 'custom',
      visibility: 'public',
      created_at: '2025-02-10T11:00:00.000Z',
      updated_at: '2025-03-15T12:00:00.000Z',
    },
    {
      id: 104,
      user_id: 1,
      name: 'Animated favourites',
      description: 'Animated features worth revisiting on a quiet evening.',
      kind: 'custom',
      visibility: 'public',
      created_at: '2025-02-14T15:00:00.000Z',
      updated_at: '2025-03-10T09:30:00.000Z',
    },
    {
      id: 105,
      user_id: 1,
      name: 'Rainy night queue',
      description: 'Longer dramas saved for the weekend.',
      kind: 'custom',
      visibility: 'private',
      created_at: '2025-02-20T20:00:00.000Z',
      updated_at: '2025-03-08T21:00:00.000Z',
    },
  ]

  const base = Date.parse('2025-03-01T12:00:00.000Z')
  const items: StoredListItem[] = [
    ...addItemsForMovies(101, watchedMovies, base),
    ...addItemsForMovies(102, watchlistMovies, base + 1_000_000),
    ...addItemsForMovies(103, nolanMovies, base + 2_000_000),
    ...addItemsForMovies(104, animationMovies, base + 3_000_000),
    ...addItemsForMovies(105, queueMovies, base + 4_000_000),
  ]

  return { lists, items }
}

// En çok yorum yazan örnek yazarlar için salt-okunur açık listeler
export function buildSeedAuthorLists(
  seedProfiles: SeedProfile[],
  reviews: Review[],
  movies: Movie[],
): {
  lists: StoredList[]
  items: StoredListItem[]
} {
  const movieMap = new Map(movies.map((m) => [m.id, m]))
  const profileByName = new Map(
    seedProfiles.map((p) => [p.username.toLowerCase(), p]),
  )

  const lists: StoredList[] = []
  const items: StoredListItem[] = []
  let nextId = 1

  const pickReviewedMovies = (
    userId: number,
    minRating: number,
    limit: number,
  ): Movie[] => {
    const seen = new Set<number>()
    const result: Movie[] = []
    const userReviews = reviews
      .filter((r) => r.user_id === userId && r.rating >= minRating)
      .sort((a, b) => b.created_at.localeCompare(a.created_at))

    for (const r of userReviews) {
      if (seen.has(r.movie_id)) continue
      const movie = movieMap.get(r.movie_id)
      if (!movie) continue
      seen.add(r.movie_id)
      result.push(movie)
      if (result.length >= limit) break
    }
    return result
  }

  const base = Date.parse('2025-01-20T12:00:00.000Z')

  const geronimo = profileByName.get('geronimo1967')
  if (geronimo) {
    const watchedId = nextId++
    lists.push({
      id: watchedId,
      user_id: geronimo.id,
      name: 'Watched',
      description: null,
      kind: 'watched',
      visibility: 'public',
      created_at: '2025-01-10T10:00:00.000Z',
      updated_at: '2025-03-14T10:00:00.000Z',
    })
    items.push(
      ...addItemsForMovies(
        watchedId,
        pickReviewedMovies(geronimo.id, 1, 12),
        base,
      ),
    )

    const favId = nextId++
    lists.push({
      id: favId,
      user_id: geronimo.id,
      name: 'Standout films',
      description: 'Highly rated picks from recent reviews.',
      kind: 'custom',
      visibility: 'public',
      created_at: '2025-01-12T10:00:00.000Z',
      updated_at: '2025-03-12T10:00:00.000Z',
    })
    items.push(
      ...addItemsForMovies(
        favId,
        pickReviewedMovies(geronimo.id, 4, 8),
        base + 500_000,
      ),
    )
  }

  const authorSpecs: Array<{
    username: string
    name: string
    description: string
    limit: number
  }> = [
    {
      username: 'r96sk',
      name: 'Five-star picks',
      description: 'Films rated 5 out of 5.',
      limit: 10,
    },
    {
      username: 'generationofswine',
      name: 'Five-star favourites',
      description: 'Top-rated films across genres.',
      limit: 10,
    },
    {
      username: 'mooney240',
      name: 'Top-rated classics',
      description: 'Five-star selections.',
      limit: 8,
    },
  ]

  for (const spec of authorSpecs) {
    const profile = profileByName.get(spec.username)
    if (!profile) continue
    const listId = nextId++
    lists.push({
      id: listId,
      user_id: profile.id,
      name: spec.name,
      description: spec.description,
      kind: 'custom',
      visibility: 'public',
      created_at: '2025-01-15T10:00:00.000Z',
      updated_at: '2025-03-11T10:00:00.000Z',
    })
    items.push(
      ...addItemsForMovies(
        listId,
        pickReviewedMovies(profile.id, 5, spec.limit),
        base + nextId * 300_000,
      ),
    )
  }

  return { lists, items }
}
