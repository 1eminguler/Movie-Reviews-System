import { readFileSync } from 'node:fs'
import { expect, type Page } from '@playwright/test'
import type { Movie, Review } from '../src/types.ts'

// Beklenen değerler demo verisinden türetilir (src/mocks/demo-data.json); veri değişirse testler de uyar.
const data = JSON.parse(
  readFileSync(new URL('../src/mocks/demo-data.json', import.meta.url), 'utf-8'),
) as { genres: { id: number; name: string }[]; movies: Movie[]; reviews: Review[] }

export const movies = data.movies
export const reviews = data.reviews
export const genres = data.genres

// Demo API'nin sabit hesabı (src/mocks/handlers.ts)
export const DEMO_USER = { username: 'demo', password: 'demo1234' }

export const MOVIES_PAGE_SIZE = 24

export function movieByTitle(title: string): Movie {
  const movie = movies.find((m) => m.title === title)
  if (!movie) throw new Error(`Demo verisinde film yok: ${title}`)
  return movie
}

export function movieById(id: number): Movie {
  const movie = movies.find((m) => m.id === id)
  if (!movie) throw new Error(`Demo verisinde id ile film yok: ${id}`)
  return movie
}

export function reviewsOf(movie: Movie): Review[] {
  return reviews.filter((r) => r.movie_id === movie.id)
}

export function reviewsByUser(username: string): Review[] {
  const target = username.toLowerCase()
  return reviews
    .filter((r) => r.username.toLowerCase() === target)
    .sort((a, b) => b.created_at.localeCompare(a.created_at))
}

export function uniqueUsername(prefix: string): string {
  const rand = Math.random().toString(36).slice(2, 8)
  return `${prefix}_${rand}`
}

// Film kartı bağlantısının erişilebilir adı: "Başlık (Yıl)"
export function cardName(movie: Movie): string {
  return movie.release_date ? `${movie.title} (${movie.release_date.slice(0, 4)})` : movie.title
}

type SortKey = 'avg_rating' | 'review_count' | 'release_date' | 'title' | 'weighted_rating'

// Demo API'nin ağırlıklı puanı (src/mocks/handlers.ts ve backend ile aynı formül, m = 5)
function weightedRating(movie: Movie): number | null {
  if (movie.review_count === 0 || movie.avg_rating === null) return null
  const c = reviews.reduce((sum, r) => sum + r.rating, 0) / reviews.length
  return (movie.review_count * movie.avg_rating + 5 * c) / (movie.review_count + 5)
}

// Demo API'nin sıralamasıyla aynı (kararlı sıralama, null'lar sonda)
export function sortMovies(list: Movie[], sort: SortKey, order: 'asc' | 'desc'): Movie[] {
  const dir = order === 'asc' ? 1 : -1
  return [...list].sort((a, b) => {
    const av = sort === 'weighted_rating' ? weightedRating(a) : a[sort]
    const bv = sort === 'weighted_rating' ? weightedRating(b) : b[sort]
    if (av === null) return 1
    if (bv === null) return -1
    return (av < bv ? -1 : av > bv ? 1 : 0) * dir
  })
}

// Film listesi sayfasındaki kartların adları, sırasıyla
function movieCards(page: Page) {
  return page.getByRole('main').getByRole('link', { name: /\(\d{4}\)$/ })
}

export async function expectMovieCards(page: Page, expected: Movie[]) {
  await expect
    .poll(() => movieCards(page).evaluateAll((links) => links.map((l) => l.getAttribute('aria-label'))))
    .toEqual(expected.slice(0, MOVIES_PAGE_SIZE).map(cardName))
}
