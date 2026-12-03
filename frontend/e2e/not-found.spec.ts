import { expect, test } from '@playwright/test'
import { movies } from './demo-data.ts'

test('bilinmeyen rota 404 sayfasını gösterir ve ana sayfaya döner', async ({ page }) => {
  await page.goto('boyle-bir-sayfa-yok')

  await expect(page.getByRole('heading', { level: 1, name: 'Page not found' })).toBeVisible()
  await page.getByRole('link', { name: 'Go to home' }).click()
  await expect(page).toHaveURL(/\/Movie-Reviews-System\/?$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Page not found' })).toHaveCount(0)
})

test('olmayan film id\'si hata durumunu gösterir', async ({ page }) => {
  const missingId = Math.max(...movies.map((m) => m.id)) + 1

  await page.goto(`movies/${missingId}`)

  const alert = page.getByRole('alert')
  await expect(alert.getByRole('heading', { name: 'Could not load movie details' })).toBeVisible()
  await expect(alert).toContainText('Movie not found')
  await expect(page.getByRole('link', { name: 'Back to movies' })).toBeVisible()
})

test('geçersiz film id\'si "Movie not found" gösterir', async ({ page }) => {
  await page.goto('movies/abc')

  await expect(page.getByRole('heading', { level: 1, name: 'Movie not found' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Browse movies' })).toBeVisible()
})
