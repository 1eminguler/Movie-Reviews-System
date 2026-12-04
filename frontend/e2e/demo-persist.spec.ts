import { expect, test } from '@playwright/test'
import { movieByTitle } from './demo-data.ts'

const nav = (page: import('@playwright/test').Page) =>
  page.getByRole('navigation', { name: 'Primary navigation' })

// Demo API değişiklikleri tarayıcıda saklar: sayfa yenilenince kullanıcı, oturum ve yorum kaybolmaz
test('demo modunda kayıt, oturum ve yorum sayfa yenilenince korunur', async ({ page }) => {
  const movie = movieByTitle('The Batman')
  const user = { username: 'kalici_kullanici', email: 'kalici@example.com', password: 'kalici-parola-1' }
  const text = 'Yenilemeden sonra da burada olmalı.'

  await page.goto('register')
  await page.getByLabel('Username').fill(user.username)
  await page.getByLabel('Email').fill(user.email)
  await page.getByLabel('Password').fill(user.password)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(nav(page).getByRole('link', { name: user.username })).toBeVisible()

  await page.goto(`movies/${movie.id}`)
  const writeSection = page.getByRole('region', { name: 'Your review' })
  await writeSection.getByRole('radio', { name: '3 stars' }).click()
  await writeSection.getByLabel('Your review (optional)').fill(text)
  // Yenilemeden önce yorum isteğinin bitmesi beklenir
  const posted = page.waitForResponse((r) => r.request().method() === 'POST' && r.url().endsWith(`/movies/${movie.id}/reviews`))
  await writeSection.getByRole('button', { name: 'Post review' }).click()
  expect((await posted).status()).toBe(201)

  await page.reload()
  await expect(nav(page).getByRole('link', { name: user.username })).toBeVisible()
  const mine = page.getByRole('region', { name: /All reviews/ }).getByRole('article').filter({ hasText: user.username })
  await expect(mine.getByText(text)).toBeVisible()
  // Yenilemeden önce bitmemiş analiz de tamamlanır (3 yıldız → neutral)
  await expect(mine.getByText('Neutral', { exact: true })).toBeVisible({ timeout: 15_000 })

  // Çıkış yapıp tekrar girilebilir: kullanıcı kaydı da saklanmıştır
  await nav(page).getByRole('button', { name: 'Sign out' }).click()
  await page.reload()
  await page.goto('login')
  await page.getByLabel('Username').fill(user.username)
  await page.getByLabel('Password').fill(user.password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(nav(page).getByRole('link', { name: user.username })).toBeVisible()
})
