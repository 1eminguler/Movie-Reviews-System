import { expect, test } from '@playwright/test'
import { expectMovieCards, movieByTitle, movies, reviewsOf, sortMovies } from './demo-data.ts'

const LABELS = { positive: 'Positive', neutral: 'Neutral', negative: 'Negative' } as const

test('film detayı başlık, ortalama puan, yorumlar ve duygu etiketlerini gösterir', async ({ page }) => {
  const movie = movieByTitle('Parasite')
  const movieReviews = reviewsOf(movie)
  expect(movieReviews.length).toBeGreaterThan(0)

  await page.goto(`movies/${movie.id}`)

  await expect(page.getByRole('heading', { level: 1, name: movie.title })).toBeVisible()
  await expect(page.getByText(movie.avg_rating!.toFixed(1), { exact: true })).toBeVisible()
  await expect(page.getByText(`from ${movie.review_count} ratings`)).toBeVisible()
  await expect(page.getByText(`Directed by ${movie.director_names.join(', ')}`)).toBeVisible()

  // Her yorum: kullanıcı adı, puan ve duygu etiketi + güven yüzdesi
  const list = page.getByRole('region', { name: /All reviews/ })
  await expect(list.getByRole('article')).toHaveCount(movieReviews.length)
  for (const review of movieReviews) {
    const item = list.getByRole('article').filter({ hasText: review.username })
    await expect(item).toHaveCount(1)
    await expect(item.getByLabel(`Rating: ${review.rating} out of 5`)).toBeVisible()
    if (review.sentiment_status === 'done' && review.sentiment_label) {
      await expect(item.getByText(LABELS[review.sentiment_label], { exact: true })).toBeVisible()
      await expect(item.getByText(`${Math.round(review.sentiment_score! * 100)}%`)).toBeVisible()
    }
  }

  // Seyirci paneli: etiket dağılımı
  const done = movieReviews.filter((r) => r.sentiment_status === 'done')
  const count = (label: string) => done.filter((r) => r.sentiment_label === label).length
  const pos = Math.round((count('positive') / done.length) * 100)
  const neu = Math.round((count('neutral') / done.length) * 100)
  const neg = Math.max(0, 100 - pos - neu)
  await expect(
    page.getByRole('progressbar', {
      name: `Sentiment distribution: ${pos}% positive, ${neu}% neutral, ${neg}% negative`,
    }),
  ).toBeVisible()
})

test('film detayındaki yönetmen bağlantısı filtrelenmiş film listesine gider', async ({ page }) => {
  const movie = movieByTitle('Parasite')
  const directorId = movie.director_ids[0]
  const directorName = movie.director_names[0]
  const expected = sortMovies(
    movies.filter((m) => m.director_ids.includes(directorId)),
    'review_count',
    'desc',
  )

  await page.goto(`movies/${movie.id}`)
  await page.getByRole('link', { name: directorName, exact: true }).click()

  await expect(page).toHaveURL(new RegExp(`/movies\\?director_id=${directorId}`))
  await expectMovieCards(page, expected)
})
