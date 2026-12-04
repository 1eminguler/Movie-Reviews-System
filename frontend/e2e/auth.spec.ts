import { expect, test } from '@playwright/test'
import { DEMO_USER, movieByTitle, reviewsOf } from './demo-data.ts'

const nav = (page: import('@playwright/test').Page) =>
  page.getByRole('navigation', { name: 'Primary navigation' })

test('demo hesabıyla giriş ve çıkış', async ({ page }) => {
  await page.goto('./')
  await nav(page).getByRole('link', { name: 'Sign in' }).click()

  await expect(page).toHaveURL(/\/login$/)
  await page.getByLabel('Username').fill(DEMO_USER.username)
  await page.getByLabel('Password').fill(DEMO_USER.password)
  await page.getByRole('button', { name: 'Sign in' }).click()

  await expect(nav(page).getByRole('link', { name: DEMO_USER.username })).toBeVisible()
  await expect(page).not.toHaveURL(/\/login$/)

  await nav(page).getByRole('button', { name: 'Sign out' }).click()
  await expect(nav(page).getByRole('link', { name: 'Sign in' })).toBeVisible()
})

test('giriş sonrası kullanıcı geldiği sayfaya (filtreleriyle) döner', async ({ page }) => {
  await page.goto('movies?sort=title&order=asc')
  await nav(page).getByRole('link', { name: 'Sign in' }).click()

  await expect(page).toHaveURL(/\/login$/)
  await page.getByLabel('Username').fill(DEMO_USER.username)
  await page.getByLabel('Password').fill(DEMO_USER.password)
  await page.getByRole('button', { name: 'Sign in' }).click()

  await expect(nav(page).getByRole('link', { name: DEMO_USER.username })).toBeVisible()
  await expect(page).toHaveURL(/\/movies\?sort=title&order=asc$/)
})

test('korumalı sayfadan girişe yönlenen kullanıcı girişten sonra o sayfaya döner', async ({ page }) => {
  await page.goto('profile')
  await expect(page).toHaveURL(/\/login$/)
  await page.getByLabel('Username').fill(DEMO_USER.username)
  await page.getByLabel('Password').fill(DEMO_USER.password)
  await page.getByRole('button', { name: 'Sign in' }).click()

  await expect(page).toHaveURL(/\/profile$/)
})

test('yanlış parola ile giriş hata mesajı verir', async ({ page }) => {
  await page.goto('login')
  await page.getByLabel('Username').fill(DEMO_USER.username)
  await page.getByLabel('Password').fill('yanlis-parola')
  await page.getByRole('button', { name: 'Sign in' }).click()

  await expect(page.getByRole('alert')).toHaveText('Incorrect username or password')
  await expect(page).toHaveURL(/\/login$/)
})

test('kayıt olan kullanıcı oturum açar, yorum ekler ve yorum listede analiz edilir', async ({ page }) => {
  const movie = movieByTitle('The Batman')
  const existing = reviewsOf(movie).length
  const user = { username: 'e2e_kullanici', email: 'e2e@example.com', password: 'e2e-parola-123' }
  const text = 'Atmosferi ve müzikleri harikaydı, kesinlikle tekrar izlerim.'

  await page.goto(`movies/${movie.id}`)
  const writeSection = page.getByRole('region', { name: 'Your review' })
  await expect(writeSection.getByText('Sign in to rate and review this film.')).toBeVisible()
  await writeSection.getByRole('link', { name: 'Create account' }).click()

  await expect(page).toHaveURL(/\/register$/)
  await page.getByLabel('Username').fill(user.username)
  await page.getByLabel('Email').fill(user.email)
  await page.getByLabel('Password').fill(user.password)
  await page.getByRole('button', { name: 'Create account' }).click()

  // Kayıt oturumu açar ve kullanıcı geldiği film sayfasına döner
  await expect(nav(page).getByRole('link', { name: user.username })).toBeVisible()
  await expect(page).toHaveURL(new RegExp(`/movies/${movie.id}$`))

  const postButton = writeSection.getByRole('button', { name: 'Post review' })
  await expect(postButton).toBeDisabled()
  await writeSection.getByRole('radio', { name: '4 stars' }).click()
  await writeSection.getByLabel('Your review (optional)').fill(text)
  await postButton.click()

  await expect(writeSection.getByText('4 / 5')).toBeVisible()
  await expect(writeSection.getByText(text)).toBeVisible()

  const list = page.getByRole('region', { name: /All reviews/ })
  await expect(list.getByRole('article')).toHaveCount(existing + 1)
  const mine = list.getByRole('article').filter({ hasText: user.username })
  await expect(mine.getByText('You', { exact: true })).toBeVisible()
  await expect(mine.getByText(text)).toBeVisible()
  await expect(mine.getByText('Analysis pending')).toBeVisible()

  // Demo API analizi birkaç saniye sonra yazar (4 yıldız → positive); liste kendiliğinden yenilenir
  await expect(mine.getByText('Positive', { exact: true })).toBeVisible({ timeout: 15_000 })
  await expect(mine.getByText('Analysis pending')).toHaveCount(0)
})
