import { expect, test } from '@playwright/test'
import { cardName, movies, sortMovies } from './demo-data.ts'

test('ana sayfa film listelerini yükler ve kartları gösterir', async ({ page }) => {
  await page.goto('./')

  // Haftanın seçkisi (tarihe göre değişir): yalnızca bir film başlığının yüklendiği denetlenir
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()

  // "Most discussed": en çok yorumlanan 20 film, demo API'nin sırasıyla
  const mostDiscussed = page
    .getByRole('main')
    .locator('section')
    .filter({ has: page.getByRole('heading', { name: 'Most discussed' }) })
  const expected = sortMovies(movies, 'review_count', 'desc').slice(0, 20)
  const cards = mostDiscussed.getByRole('link', { name: /\(\d{4}\)$/ })
  await expect(cards).toHaveCount(expected.length)
  await expect(cards.first()).toHaveAccessibleName(cardName(expected[0]))
  await expect(cards.first()).toBeVisible()

  // "Highest rated": en çok yorumlanan 60 film içinden en az 5 yorumlu olanlar, puana göre
  const ranked = page.getByRole('region', { name: 'Highest rated' })
  const pool = sortMovies(movies, 'review_count', 'desc')
    .slice(0, 60)
    .filter((m) => m.review_count >= 5)
    .sort((a, b) => (b.avg_rating ?? 0) - (a.avg_rating ?? 0) || b.review_count - a.review_count)
  await expect(ranked.getByRole('listitem')).toHaveCount(Math.min(8, pool.length))
  await expect(ranked.getByRole('listitem').first()).toContainText(pool[0].title)
})

test('ana sayfadaki karttan film detayına gidilir', async ({ page }) => {
  const first = sortMovies(movies, 'review_count', 'desc')[0]
  await page.goto('./')

  await page.getByRole('link', { name: cardName(first), exact: true }).first().click()

  await expect(page).toHaveURL(new RegExp(`/movies/${first.id}$`))
  await expect(page.getByRole('heading', { level: 1, name: first.title })).toBeVisible()
})
