import { delay, http, HttpResponse } from 'msw'
import { API_URL } from '../config.ts'
import type {
  Director,
  Genre,
  ListCreate,
  ListDetail,
  ListUpdate,
  ListVisibility,
  Movie,
  MyListMembership,
  Paginated,
  ProfileUpdate,
  PublicUser,
  Review,
  SentimentLabel,
  User,
} from '../types.ts'
import {
  arrayBufferToDataUrl,
  buildSeedProfiles,
  type DemoUser,
  safeDecodeParam,
  toReviewWithMovie,
} from './profiles.ts'
import {
  buildDefaultDemoLists,
  buildListSummary,
  buildSeedAuthorLists,
  createBuiltInListsForUser,
  sortUserLists,
  type StoredList,
  type StoredListItem,
} from './seed-lists.ts'

// Demo modu: backend olmadan arayüzü gerçek veri örnekleriyle göstermek için.
// Veri yerel veritabanından alınmış popüler filmlerdir; duygu etiketleri örnek amaçlıdır.
interface DemoData {
  genres: Genre[]
  directors: Director[]
  movies: Movie[]
  reviews: Review[]
}

const ANALYSIS_MS = 2500
// Backend'deki WEIGHTED_RATING_MIN_REVIEWS varsayılanıyla aynı
const WEIGHTED_MIN_REVIEWS = 5
const LATENCY_MS = 250

// Demo ziyaretçisinin değişiklikleri (kayıt olan kullanıcılar, oturumlar, yazılan yorumlar, profiller, listeler)
// tarayıcıda bu anahtarda tutulur; sayfa yenilense de kalır.
const STORAGE_KEY = 'movie_reviews_demo_v1'
// Yeni kullanıcı kimlikleri örnek verideki kullanıcılarla (yorum sahipleri) çakışmasın
const FIRST_NEW_USER_ID = 1_000_000
const FIRST_CUSTOM_LIST_ID = 10_000
const MAX_AVATAR_BYTES = 2 * 1024 * 1024
const AVATAR_MIME_TYPES = new Set(['image/jpeg', 'image/png', 'image/webp'])
const USERNAME_PATTERN = /^[A-Za-z0-9_.]{3,50}$/
const RESERVED_EMAIL_DOMAIN = /@(?:[^@\s]+\.)?(?:test|example|invalid|localhost|local)$/i

const DEFAULT_DEMO_USER: DemoUser = {
  id: 1,
  username: 'demo',
  email: 'demo@example.com',
  password: 'demo1234',
  display_name: 'Demo Viewer',
  bio: 'Keeping notes on films watched across sci-fi, animation, and weekend double features.',
  avatar_url: null,
  created_at: '2025-01-15T12:00:00.000Z',
}

interface StoredState {
  users: DemoUser[]
  tokens: [string, number][]
  reviews: Review[]
  nextReviewId: number
  lists?: StoredList[]
  listItems?: StoredListItem[]
  nextListId?: number
}

// Depolamaya erişilemezse (gizli sekme, engellenmiş çerez) demo eskisi gibi bellekte çalışır
function loadState(storage: Storage | undefined): StoredState | null {
  try {
    const raw = storage?.getItem(STORAGE_KEY)
    if (!raw) return null
    const state = JSON.parse(raw) as StoredState
    if (
      !Array.isArray(state.users) ||
      !Array.isArray(state.tokens) ||
      !Array.isArray(state.reviews)
    ) {
      return null
    }
    return state
  } catch {
    return null
  }
}

export function createHandlers(data: DemoData, storage?: Storage) {
  const movies = data.movies.map((m) => ({ ...m }))
  const movieMap = new Map(movies.map((m) => [m.id, m]))
  const reviews = data.reviews.map((r) => ({ ...r }))
  const stored = loadState(storage)

  const users: DemoUser[] = stored?.users
    ? stored.users.map((u) => ({
        ...u,
        display_name: u.display_name ?? null,
        bio: u.bio ?? null,
        avatar_url: u.avatar_url ?? null,
      }))
    : [{ ...DEFAULT_DEMO_USER }]

  const tokens = new Map<string, number>(stored?.tokens ?? [])
  let nextReviewId = Math.max(
    stored?.nextReviewId ?? 0,
    ...reviews.map((r) => r.id + 1),
  )

  const seedProfiles = buildSeedProfiles(reviews, users)
  const seedListsBundle = buildSeedAuthorLists(seedProfiles, reviews, movies)
  const seedLists = seedListsBundle.lists
  const seedListItems = seedListsBundle.items

  const defaultDemoBundle = buildDefaultDemoLists(movies)
  const lists: StoredList[] = stored?.lists
    ? stored.lists.map((l) => ({ ...l }))
    : defaultDemoBundle.lists
  const listItems: StoredListItem[] = stored?.listItems
    ? stored.listItems.map((it) => ({ ...it }))
    : stored?.lists
      ? []
      : defaultDemoBundle.items

  // Eski kayıtlı kullanıcıların eksik yerleşik listeleri açılışta tamamlanır
  let nextListId = Math.max(
    stored?.nextListId ?? FIRST_CUSTOM_LIST_ID,
    ...lists.map((l) => l.id + 1),
    FIRST_CUSTOM_LIST_ID,
  )
  for (const user of users) {
    const hasWatched = lists.some(
      (l) => l.user_id === user.id && l.kind === 'watched',
    )
    const hasWatchlist = lists.some(
      (l) => l.user_id === user.id && l.kind === 'watchlist',
    )
    if (!hasWatched || !hasWatchlist) {
      const nowIso = new Date().toISOString()
      const created = createBuiltInListsForUser(user.id, nextListId, nowIso)
      nextListId += 2
      if (!hasWatched) lists.push(created[0])
      if (!hasWatchlist) lists.push(created[1])
    }
  }

  // Yalnızca demo kullanıcılarının yorumları saklanır; örnek veri her açılışta JSON'dan gelir
  const isOwnReview = (r: Review) => users.some((u) => u.id === r.user_id)

  function saveState() {
    try {
      const state: StoredState = {
        users,
        tokens: [...tokens],
        reviews: reviews.filter(isOwnReview),
        nextReviewId,
        lists,
        listItems,
        nextListId,
      }
      storage?.setItem(STORAGE_KEY, JSON.stringify(state))
    } catch {
      // Depolama dolu ya da engelli: değişiklikler yalnızca bu oturumda kalır
    }
  }

  const toUser = (u: DemoUser): User => ({
    id: u.id,
    username: u.username,
    email: u.email,
    display_name: u.display_name ?? null,
    bio: u.bio ?? null,
    avatar_url: u.avatar_url ?? null,
    created_at: u.created_at,
  })
  const url = (path: string) => `${API_URL}${path}`
  const error = (status: number, detail: string) =>
    HttpResponse.json({ detail }, { status })

  function currentUser(request: Request) {
    const header = request.headers.get('Authorization') ?? ''
    const userId = tokens.get(header.replace(/^Bearer /, ''))
    return users.find((u) => u.id === userId)
  }

  function findProfileByUsername(username: string) {
    const target = username.trim().toLowerCase()
    const demoUser = users.find((u) => u.username.toLowerCase() === target)
    if (demoUser) return { kind: 'demo' as const, profile: demoUser }
    const seedUser = seedProfiles.find(
      (p) => p.username.toLowerCase() === target,
    )
    if (seedUser) return { kind: 'seed' as const, profile: seedUser }
    return null
  }

  function isUsernameTaken(username: string, excludeUserId?: number): boolean {
    const target = username.trim().toLowerCase()
    if (
      users.some(
        (u) => u.id !== excludeUserId && u.username.toLowerCase() === target,
      )
    ) {
      return true
    }
    return seedProfiles.some((p) => p.username.toLowerCase() === target)
  }

  function ownerUsernameById(userId: number): string {
    return (
      users.find((u) => u.id === userId)?.username ??
      seedProfiles.find((p) => p.id === userId)?.username ??
      'unknown'
    )
  }

  function allListsForUser(userId: number, includePrivate: boolean): StoredList[] {
    const combined = [
      ...lists.filter((l) => l.user_id === userId),
      ...seedLists.filter((l) => l.user_id === userId),
    ]
    const visible = includePrivate
      ? combined
      : combined.filter((l) => l.visibility === 'public')
    return sortUserLists(visible)
  }

  // Backend'deki Bayesian ağırlıklı puan: W = (v·R + m·C) / (v + m); C tüm yorumların ortalaması,
  // yorumsuz filmde null (sıralamada sona kalır)
  function sortValueOf(sort: string): (m: Movie) => Movie[keyof Movie] {
    if (sort !== 'weighted_rating') return (m) => m[sort as keyof Movie]
    const c =
      reviews.reduce((sum, r) => sum + r.rating, 0) / Math.max(reviews.length, 1)
    return (m) =>
      m.review_count > 0 && m.avg_rating !== null
        ? (m.review_count * m.avg_rating + WEIGHTED_MIN_REVIEWS * c) /
          (m.review_count + WEIGHTED_MIN_REVIEWS)
        : null
  }

  function paginate<T>(
    items: T[],
    params: URLSearchParams,
  ): Paginated<T> | Response {
    const page = Number(params.get('page') ?? 1)
    const pageSize = Number(params.get('page_size') ?? 20)
    if (pageSize > 100) return error(422, 'page_size: en fazla 100 olmalı')
    if (page < 1 || pageSize < 1) return error(422, 'page: en az 1 olmalı')
    return {
      items: items.slice((page - 1) * pageSize, page * pageSize),
      total: items.length,
      page,
      page_size: pageSize,
    }
  }

  function refreshMovie(movieId: number) {
    const movie = movies.find((m) => m.id === movieId)
    if (!movie) return
    const ratings = reviews
      .filter((r) => r.movie_id === movieId)
      .map((r) => r.rating)
    movie.review_count = ratings.length
    movie.avg_rating = ratings.length
      ? Math.round(
          (ratings.reduce((a, b) => a + b, 0) / ratings.length) * 100,
        ) / 100
      : null
  }

  // Backend'deki arka plan analizini taklit eder: metin varsa birkaç saniye sonra sonuç yazılır
  function scheduleAnalysis(review: Review) {
    if (!review.review_text) return
    const text = review.review_text
    setTimeout(() => {
      if (review.review_text !== text) return
      const label: SentimentLabel =
        review.rating >= 4
          ? 'positive'
          : review.rating === 3
            ? 'neutral'
            : 'negative'
      review.sentiment_label = label
      review.sentiment_score = 0.82
      review.sentiment_status = 'done'
      saveState()
    }, ANALYSIS_MS)
  }

  function applyText(review: Review, text: string | null | undefined) {
    const clean = text && text.trim() ? text : null
    review.review_text = clean
    review.sentiment_label = null
    review.sentiment_score = null
    review.sentiment_status = clean ? 'pending' : 'skipped'
  }

  const year = (m: Movie) =>
    m.release_date ? Number(m.release_date.slice(0, 4)) : null

  // Kayıtlı yorumlar örnek veriye eklenir; film ortalamaları yeniden hesaplanır, analizi yarıda
  // kalmış (pending) yorumlar yeniden sıraya alınır
  if (stored) {
    for (const review of stored.reviews) {
      reviews.push(review)
      if (review.sentiment_status === 'pending') scheduleAnalysis(review)
    }
    for (const movieId of new Set(stored.reviews.map((r) => r.movie_id))) {
      refreshMovie(movieId)
    }
  }

  return [
    http.all(url('/*'), async () => {
      await delay(LATENCY_MS)
    }),

    http.post(url('/auth/register'), async ({ request }) => {
      const body = (await request.json()) as {
        username: string
        email: string
        password: string
      }
      if (!body.username || body.username.length < 3) {
        return error(422, 'username: en az 3 karakter olmalı')
      }
      if (!body.password || body.password.length < 8) {
        return error(422, 'password: en az 8 karakter olmalı')
      }
      // Backend'deki email-validator özel kullanımlı alan adlarını (.test, .invalid vb.) reddeder
      if (RESERVED_EMAIL_DOMAIN.test(body.email ?? '')) {
        return error(422, 'email: geçerli bir email adresi değil')
      }
      if (isUsernameTaken(body.username)) {
        return error(409, 'Bu kullanıcı adı zaten kullanımda')
      }
      if (users.some((u) => u.email === body.email)) {
        return error(409, 'Bu email zaten kullanımda')
      }
      const id = Math.max(FIRST_NEW_USER_ID, ...users.map((u) => u.id + 1))
      const nowIso = new Date().toISOString()
      const user: DemoUser = {
        id,
        username: body.username,
        email: body.email,
        password: body.password,
        display_name: null,
        bio: null,
        avatar_url: null,
        created_at: nowIso,
      }
      users.push(user)
      const builtIn = createBuiltInListsForUser(id, nextListId, nowIso)
      nextListId += 2
      lists.push(...builtIn)
      saveState()
      return HttpResponse.json(toUser(user), { status: 201 })
    }),

    http.post(url('/auth/login'), async ({ request }) => {
      const form = new URLSearchParams(await request.text())
      const user = users.find(
        (u) =>
          u.username === form.get('username') &&
          u.password === form.get('password'),
      )
      if (!user) return error(401, 'Kullanıcı adı veya şifre hatalı')
      const token = crypto.randomUUID()
      tokens.set(token, user.id)
      saveState()
      return HttpResponse.json({ access_token: token, token_type: 'bearer' })
    }),

    // /users/me* yolları /users/:username* yollarından önce tanımlanmalı
    http.get(url('/users/me'), ({ request }) => {
      const user = currentUser(request)
      if (!user) return error(401, 'Geçersiz veya süresi dolmuş token')
      return HttpResponse.json(toUser(user))
    }),

    http.patch(url('/users/me'), async ({ request }) => {
      const user = currentUser(request)
      if (!user) return error(401, 'Geçersiz veya süresi dolmuş token')

      const body = (await request.json()) as ProfileUpdate

      if (body.username !== undefined) {
        const nextUsername = body.username.trim()
        if (nextUsername !== user.username && !USERNAME_PATTERN.test(nextUsername)) {
          return error(
            422,
            'Username must be 3 to 50 characters using letters, digits, underscores, or dots.',
          )
        }
        if (isUsernameTaken(nextUsername, user.id)) {
          return error(409, 'Bu kullanıcı adı zaten kullanımda')
        }
        user.username = nextUsername
        for (const r of reviews) {
          if (r.user_id === user.id) {
            r.username = nextUsername
          }
        }
      }

      if (body.display_name !== undefined) {
        const clean = body.display_name?.trim() ?? ''
        if (clean.length > 50) {
          return error(422, 'Display name must be 50 characters or fewer.')
        }
        user.display_name = clean || null
      }

      if (body.bio !== undefined) {
        const clean = body.bio?.trim() ?? ''
        if (clean.length > 500) {
          return error(422, 'Bio must be 500 characters or fewer.')
        }
        user.bio = clean || null
      }

      saveState()
      return HttpResponse.json(toUser(user))
    }),

    http.put(url('/users/me/avatar'), async ({ request }) => {
      const user = currentUser(request)
      if (!user) return error(401, 'Geçersiz veya süresi dolmuş token')

      const formData = await request.formData()
      const file = formData.get('file')
      if (!(file instanceof File)) {
        return error(422, 'Desteklenmeyen dosya türü')
      }
      if (!AVATAR_MIME_TYPES.has(file.type)) {
        return error(422, 'Desteklenmeyen dosya türü')
      }
      if (file.size > MAX_AVATAR_BYTES) {
        return error(413, 'Dosya çok büyük')
      }

      const buffer = await file.arrayBuffer()
      user.avatar_url = arrayBufferToDataUrl(buffer, file.type)
      saveState()
      return HttpResponse.json(toUser(user))
    }),

    http.delete(url('/users/me/avatar'), ({ request }) => {
      const user = currentUser(request)
      if (!user) return error(401, 'Geçersiz veya süresi dolmuş token')
      user.avatar_url = null
      saveState()
      return new HttpResponse(null, { status: 204 })
    }),

    http.get(url('/users/me/reviews'), ({ request }) => {
      const user = currentUser(request)
      if (!user) return error(401, 'Geçersiz veya süresi dolmuş token')
      const list = reviews
        .filter((r) => r.user_id === user.id)
        .sort((a, b) => b.created_at.localeCompare(a.created_at))
        .map((r) => toReviewWithMovie(r, movieMap))
      const result = paginate(list, new URL(request.url).searchParams)
      return result instanceof Response ? result : HttpResponse.json(result)
    }),

    http.get(url('/users/:username/reviews'), ({ params, request }) => {
      const username = safeDecodeParam(params.username)
      const found = findProfileByUsername(username)
      if (!found) return error(404, 'Kullanıcı bulunamadı')

      const list = reviews
        .filter((r) => r.user_id === found.profile.id)
        .sort((a, b) => b.created_at.localeCompare(a.created_at))
        .map((r) => toReviewWithMovie(r, movieMap))
      const result = paginate(list, new URL(request.url).searchParams)
      return result instanceof Response ? result : HttpResponse.json(result)
    }),

    http.get(url('/users/:username/lists'), ({ params, request }) => {
      const username = safeDecodeParam(params.username)
      const found = findProfileByUsername(username)
      if (!found) return error(404, 'Kullanıcı bulunamadı')

      const viewer = currentUser(request)
      const isOwner = Boolean(viewer && viewer.id === found.profile.id)
      const userLists = allListsForUser(found.profile.id, isOwner)
      const itemSource = found.kind === 'demo' ? listItems : seedListItems

      return HttpResponse.json(
        userLists.map((l) => buildListSummary(l, itemSource, movieMap)),
      )
    }),

    http.get(url('/users/:username'), ({ params }) => {
      const username = safeDecodeParam(params.username)
      const found = findProfileByUsername(username)
      if (!found) return error(404, 'Kullanıcı bulunamadı')

      const p = found.profile
      const reviewCount = reviews.filter((r) => r.user_id === p.id).length
      const publicListCount = allListsForUser(p.id, false).length

      const publicUser: PublicUser = {
        id: p.id,
        username: p.username,
        display_name: p.display_name ?? null,
        bio: p.bio ?? null,
        avatar_url: p.avatar_url ?? null,
        created_at: p.created_at,
        review_count: reviewCount,
        list_count: publicListCount,
      }
      return HttpResponse.json(publicUser)
    }),

    http.get(url('/lists/:id'), ({ params, request }) => {
      const listId = Number(params.id)
      const demoList = lists.find((l) => l.id === listId)
      const seedList = demoList ? undefined : seedLists.find((l) => l.id === listId)
      const list = demoList ?? seedList
      if (!list) return error(404, 'Liste bulunamadı')

      const viewer = currentUser(request)
      const isOwner = Boolean(viewer && viewer.id === list.user_id)
      if (list.visibility === 'private' && !isOwner) {
        return error(404, 'Liste bulunamadı')
      }

      const itemSource = demoList ? listItems : seedListItems
      const sortedItems = itemSource
        .filter((it) => it.list_id === list.id)
        .sort((a, b) => b.added_at.localeCompare(a.added_at))
      const listMovies = sortedItems
        .map((it) => movieMap.get(it.movie_id))
        .filter((m): m is Movie => Boolean(m))

      const paged = paginate(listMovies, new URL(request.url).searchParams)
      if (paged instanceof Response) return paged

      const summary = buildListSummary(list, itemSource, movieMap)
      const detail: ListDetail = {
        ...summary,
        owner_username: ownerUsernameById(list.user_id),
        items: paged,
      }
      return HttpResponse.json(detail)
    }),

    http.post(url('/lists'), async ({ request }) => {
      const user = currentUser(request)
      if (!user) return error(401, 'Geçersiz veya süresi dolmuş token')

      const body = (await request.json()) as ListCreate
      const name = (body.name ?? '').trim()
      if (!name || name.length > 100) {
        return error(422, 'List name must be between 1 and 100 characters.')
      }
      const desc = body.description?.trim() ? body.description.trim() : null
      if (desc && desc.length > 500) {
        return error(422, 'Description must be 500 characters or fewer.')
      }
      const visibility: ListVisibility =
        body.visibility === 'public' ? 'public' : 'private'

      if (
        lists.some(
          (l) =>
            l.user_id === user.id &&
            l.name.toLowerCase() === name.toLowerCase(),
        )
      ) {
        return error(409, 'Bu isimde bir listeniz zaten var')
      }

      const nowIso = new Date().toISOString()
      const created: StoredList = {
        id: nextListId++,
        user_id: user.id,
        name,
        description: desc,
        kind: 'custom',
        visibility,
        created_at: nowIso,
        updated_at: nowIso,
      }
      lists.push(created)
      saveState()
      return HttpResponse.json(buildListSummary(created, listItems, movieMap), {
        status: 201,
      })
    }),

    http.patch(url('/lists/:id'), async ({ params, request }) => {
      const user = currentUser(request)
      if (!user) return error(401, 'Geçersiz veya süresi dolmuş token')

      const listId = Number(params.id)
      const list = lists.find((l) => l.id === listId && l.user_id === user.id)
      if (!list) return error(404, 'Liste bulunamadı')

      const body = (await request.json()) as ListUpdate

      if (list.kind !== 'custom') {
        if (body.visibility !== undefined) {
          list.visibility = body.visibility === 'public' ? 'public' : 'private'
          list.updated_at = new Date().toISOString()
          saveState()
        }
        return HttpResponse.json(buildListSummary(list, listItems, movieMap))
      }

      if (body.name !== undefined) {
        const nextName = body.name.trim()
        if (!nextName || nextName.length > 100) {
          return error(422, 'List name must be between 1 and 100 characters.')
        }
        if (
          lists.some(
            (l) =>
              l.id !== list.id &&
              l.user_id === user.id &&
              l.name.toLowerCase() === nextName.toLowerCase(),
          )
        ) {
          return error(409, 'Bu isimde bir listeniz zaten var')
        }
        list.name = nextName
      }

      if (body.description !== undefined) {
        const clean = body.description?.trim() ?? ''
        if (clean.length > 500) {
          return error(422, 'Description must be 500 characters or fewer.')
        }
        list.description = clean || null
      }

      if (body.visibility !== undefined) {
        list.visibility = body.visibility === 'public' ? 'public' : 'private'
      }

      list.updated_at = new Date().toISOString()
      saveState()
      return HttpResponse.json(buildListSummary(list, listItems, movieMap))
    }),

    http.delete(url('/lists/:id'), ({ params, request }) => {
      const user = currentUser(request)
      if (!user) return error(401, 'Geçersiz veya süresi dolmuş token')

      const listId = Number(params.id)
      const idx = lists.findIndex(
        (l) => l.id === listId && l.user_id === user.id,
      )
      if (idx === -1) return error(404, 'Liste bulunamadı')
      if (lists[idx].kind !== 'custom') {
        return error(409, 'Yerleşik listeler silinemez')
      }

      lists.splice(idx, 1)
      for (let i = listItems.length - 1; i >= 0; i--) {
        if (listItems[i].list_id === listId) {
          listItems.splice(i, 1)
        }
      }
      saveState()
      return new HttpResponse(null, { status: 204 })
    }),

    http.post(url('/lists/:id/items'), async ({ params, request }) => {
      const user = currentUser(request)
      if (!user) return error(401, 'Geçersiz veya süresi dolmuş token')

      const listId = Number(params.id)
      const list = lists.find((l) => l.id === listId && l.user_id === user.id)
      if (!list) return error(404, 'Liste bulunamadı')

      const body = (await request.json()) as { movie_id: number }
      const movieId = Number(body.movie_id)
      if (!movieMap.has(movieId)) return error(404, 'Film bulunamadı')
      if (
        listItems.some((it) => it.list_id === listId && it.movie_id === movieId)
      ) {
        return error(409, 'Film zaten bu listede')
      }

      const nowIso = new Date().toISOString()
      listItems.push({ list_id: listId, movie_id: movieId, added_at: nowIso })
      list.updated_at = nowIso
      saveState()
      return HttpResponse.json({ ok: true }, { status: 201 })
    }),

    http.delete(url('/lists/:id/items/:movie_id'), ({ params, request }) => {
      const user = currentUser(request)
      if (!user) return error(401, 'Geçersiz veya süresi dolmuş token')

      const listId = Number(params.id)
      const movieId = Number(params.movie_id)
      const list = lists.find((l) => l.id === listId && l.user_id === user.id)
      if (!list) return error(404, 'Liste bulunamadı')

      const idx = listItems.findIndex(
        (it) => it.list_id === listId && it.movie_id === movieId,
      )
      if (idx === -1) return error(404, 'Film bu listede değil')

      listItems.splice(idx, 1)
      list.updated_at = new Date().toISOString()
      saveState()
      return new HttpResponse(null, { status: 204 })
    }),

    http.get(url('/movies/:id/my-lists'), ({ params, request }) => {
      const user = currentUser(request)
      if (!user) return error(401, 'Geçersiz veya süresi dolmuş token')

      const movieId = Number(params.id)
      if (!movieMap.has(movieId)) return error(404, 'Film bulunamadı')

      const userLists = allListsForUser(user.id, true)
      const memberships: MyListMembership[] = userLists.map((l) => ({
        id: l.id,
        name: l.name,
        kind: l.kind,
        visibility: l.visibility,
        contains: listItems.some(
          (it) => it.list_id === l.id && it.movie_id === movieId,
        ),
      }))
      return HttpResponse.json(memberships)
    }),

    http.get(url('/genres'), () => HttpResponse.json(data.genres)),

    http.get(url('/directors'), ({ request }) => {
      const params = new URL(request.url).searchParams
      const search = (params.get('search') ?? '').toLowerCase()
      const limit = Math.min(Number(params.get('limit') ?? 20), 50)
      return HttpResponse.json(
        data.directors
          .filter((d) => d.name.toLowerCase().includes(search))
          .slice(0, limit),
      )
    }),

    http.get(url('/movies'), ({ request }) => {
      const p = new URL(request.url).searchParams
      const num = (k: string) => (p.get(k) ? Number(p.get(k)) : null)
      const search = p.get('search')?.trim().toLowerCase()
      let list = movies.filter((m) => {
        const y = year(m)
        return (
          (!search || m.title.toLowerCase().includes(search)) &&
          (num('genre_id') === null || m.genre_ids.includes(num('genre_id')!)) &&
          (num('director_id') === null ||
            m.director_ids.includes(num('director_id')!)) &&
          (num('year_min') === null || (y !== null && y >= num('year_min')!)) &&
          (num('year_max') === null || (y !== null && y <= num('year_max')!)) &&
          (num('runtime_min') === null ||
            (m.runtime !== null && m.runtime >= num('runtime_min')!)) &&
          (num('runtime_max') === null ||
            (m.runtime !== null && m.runtime <= num('runtime_max')!)) &&
          (!p.get('certification') ||
            m.certification === p.get('certification')) &&
          (!p.get('language') || m.original_language === p.get('language'))
        )
      })
      const sort = p.get('sort') ?? 'avg_rating'
      const dir = p.get('order') === 'asc' ? 1 : -1
      const sortValue = sortValueOf(sort)
      list = [...list].sort((a, b) => {
        const av = sortValue(a)
        const bv = sortValue(b)
        if (av === null) return 1
        if (bv === null) return -1
        return (av < bv ? -1 : av > bv ? 1 : 0) * dir
      })
      const result = paginate(list, p)
      return result instanceof Response ? result : HttpResponse.json(result)
    }),

    http.get(url('/movies/:id'), ({ params }) => {
      const movie = movies.find((m) => m.id === Number(params.id))
      return movie ? HttpResponse.json(movie) : error(404, 'Film bulunamadı')
    }),

    http.get(url('/movies/:id/reviews'), ({ params, request }) => {
      const list = reviews
        .filter((r) => r.movie_id === Number(params.id))
        .sort((a, b) => b.created_at.localeCompare(a.created_at))
      const result = paginate(list, new URL(request.url).searchParams)
      return result instanceof Response ? result : HttpResponse.json(result)
    }),

    http.post(url('/movies/:id/reviews'), async ({ params, request }) => {
      const user = currentUser(request)
      if (!user) return error(401, 'Geçersiz veya süresi dolmuş token')
      const movieId = Number(params.id)
      if (!movies.some((m) => m.id === movieId)) {
        return error(404, 'Film bulunamadı')
      }
      if (reviews.some((r) => r.movie_id === movieId && r.user_id === user.id)) {
        return error(409, 'Bu filme zaten yorum yaptınız')
      }
      const body = (await request.json()) as {
        rating: number
        review_text: string | null
      }
      if (!Number.isInteger(body.rating) || body.rating < 1 || body.rating > 5) {
        return error(422, 'rating: en az 1, en fazla 5 olmalı')
      }
      const now = new Date().toISOString()
      const review: Review = {
        id: nextReviewId++,
        movie_id: movieId,
        user_id: user.id,
        username: user.username,
        rating: body.rating,
        review_text: null,
        sentiment_label: null,
        sentiment_score: null,
        sentiment_status: 'skipped',
        created_at: now,
        updated_at: now,
      }
      applyText(review, body.review_text)
      reviews.push(review)
      refreshMovie(movieId)
      scheduleAnalysis(review)
      saveState()
      return HttpResponse.json(review, { status: 201 })
    }),

    http.get(url('/movies/:id/reviews/me'), ({ params, request }) => {
      const user = currentUser(request)
      if (!user) return error(401, 'Geçersiz veya süresi dolmuş token')
      const review = reviews.find(
        (r) => r.movie_id === Number(params.id) && r.user_id === user.id,
      )
      return review ? HttpResponse.json(review) : error(404, 'Yorum bulunamadı')
    }),

    http.patch(url('/movies/:id/reviews/me'), async ({ params, request }) => {
      const user = currentUser(request)
      if (!user) return error(401, 'Geçersiz veya süresi dolmuş token')
      const review = reviews.find(
        (r) => r.movie_id === Number(params.id) && r.user_id === user.id,
      )
      if (!review) return error(404, 'Yorum bulunamadı')
      const body = (await request.json()) as {
        rating?: number
        review_text?: string | null
      }
      if (body.rating !== undefined) review.rating = body.rating
      if ('review_text' in body && body.review_text !== review.review_text) {
        applyText(review, body.review_text)
        scheduleAnalysis(review)
      }
      review.updated_at = new Date().toISOString()
      refreshMovie(review.movie_id)
      saveState()
      return HttpResponse.json(review)
    }),

    http.delete(url('/movies/:id/reviews/me'), ({ params, request }) => {
      const user = currentUser(request)
      if (!user) return error(401, 'Geçersiz veya süresi dolmuş token')
      const index = reviews.findIndex(
        (r) => r.movie_id === Number(params.id) && r.user_id === user.id,
      )
      if (index === -1) return error(404, 'Yorum bulunamadı')
      const [removed] = reviews.splice(index, 1)
      refreshMovie(removed.movie_id)
      saveState()
      return new HttpResponse(null, { status: 204 })
    }),

    http.get(url('/movies/:id/sentiment-summary'), ({ params }) => {
      const movieId = Number(params.id)
      if (!movies.some((m) => m.id === movieId)) {
        return error(404, 'Film bulunamadı')
      }
      const summary = { positive: 0, neutral: 0, negative: 0, pending: 0 }
      for (const r of reviews) {
        if (r.movie_id !== movieId) continue
        if (r.sentiment_status === 'pending') summary.pending++
        else if (r.sentiment_status === 'done' && r.sentiment_label) {
          summary[r.sentiment_label]++
        }
      }
      return HttpResponse.json(summary)
    }),
  ]
}
