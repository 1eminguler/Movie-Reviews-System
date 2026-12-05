import { expect, test } from '@playwright/test'
import {
  movieById,
  movieByTitle,
  reviewsByUser,
  reviewsOf,
  uniqueUsername,
} from './demo-data.ts'

const nav = (page: import('@playwright/test').Page) =>
  page.getByRole('navigation', { name: 'Primary navigation' })

// Geçerli 16x16 RGB PNG verisi (avatar yükleme testi için)
const PNG_16X16 = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAAAFklEQVR4nGN4ZhlAEmIY1TCqYfhqAACx/m8Q9hD55gAAAABJRU5ErkJggg==',
  'base64',
)

async function registerFreshUser(
  page: import('@playwright/test').Page,
  prefix: string,
) {
  const username = uniqueUsername(prefix)
  const password = 'e2e-password-123'
  await page.goto('register')
  await page.getByLabel('Username').fill(username)
  await page.getByLabel('Email').fill(`${username}@example.com`)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(nav(page).getByRole('link', { name: username })).toBeVisible()
  return { username, password }
}

test('film detayındaki yorum yazarının bağlantısı kullanıcı profiline gider', async ({
  page,
}) => {
  const movie = movieByTitle('Parasite')
  const newestReview = [...reviewsOf(movie)].sort((a, b) =>
    b.created_at.localeCompare(a.created_at),
  )[0]
  const authorReviews = reviewsByUser(newestReview.username)

  await page.goto(`movies/${movie.id}`)
  const list = page.getByRole('region', { name: /All reviews/ })
  await list
    .getByRole('link', { name: newestReview.username, exact: true })
    .first()
    .click()

  await expect(page).toHaveURL(
    new RegExp(`/u/${encodeURIComponent(newestReview.username)}$`),
  )
  await expect(
    page.getByRole('heading', { level: 1, name: newestReview.username }),
  ).toBeVisible()

  const stats = page.getByRole('region', { name: 'Profile statistics' })
  await expect(stats).toContainText(String(authorReviews.length))

  const reviewsSection = page.getByRole('region', { name: 'Reviews' })
  const articles = reviewsSection.getByRole('article')
  const checkCount = Math.min(3, authorReviews.length)
  for (let i = 0; i < checkCount; i++) {
    const expectedMovie = movieById(authorReviews[i].movie_id)
    await expect(articles.nth(i)).toContainText(expectedMovie.title)
  }
})

test('profil düzenleme görünen ad, hakkında ve kullanıcı adı çakışmasını doğrular', async ({
  page,
}) => {
  const { username } = await registerFreshUser(page, 'prof')
  const nextUsername = uniqueUsername('renamed')

  await page.goto('profile')
  await page.getByRole('link', { name: 'Edit profile' }).click()
  await expect(page).toHaveURL(/\/settings\/profile$/)

  await page.getByLabel('Display name').fill('Ada Lovelace')
  await page
    .getByLabel('About')
    .fill('Watching slow cinema and classic thrillers.')
  await page.getByRole('button', { name: 'Save changes' }).click()

  await expect(page).toHaveURL(new RegExp(`/u/${username}$`))
  await expect(
    page.getByRole('heading', { level: 1, name: 'Ada Lovelace' }),
  ).toBeVisible()
  await expect(
    page.getByText('Watching slow cinema and classic thrillers.'),
  ).toBeVisible()

  await page.goto('settings/profile')
  await page.getByLabel('Username').fill('r96sk')
  await page.getByRole('button', { name: 'Save changes' }).click()

  await expect(page.locator('#profile-username-error')).toHaveText(
    'That username is already taken',
  )

  await page.getByLabel('Username').fill(nextUsername)
  await page.getByRole('button', { name: 'Save changes' }).click()

  await expect(page).toHaveURL(new RegExp(`/u/${nextUsername}$`))
  await expect(page.getByText(`@${nextUsername}`)).toBeVisible()
})

test('boşluklu kullanıcı adı olan hesap adını değiştirmeden profilini kaydedebilir', async ({
  page,
}) => {
  const username = `Film Sever ${Math.random().toString(36).slice(2, 7)}`
  await page.goto('register')
  await page.getByLabel('Username').fill(username)
  await page.getByLabel('Email').fill(`${username.replaceAll(' ', '_')}@example.com`)
  await page.getByLabel('Password').fill('e2e-password-123')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(nav(page).getByRole('link', { name: username })).toBeVisible()

  await page.goto('settings/profile')
  await page.getByLabel('About').fill('Only the about line changes.')
  await page.getByRole('button', { name: 'Save changes' }).click()

  await expect(page).toHaveURL(new RegExp(`/u/${encodeURIComponent(username)}$`))
  await expect(page.getByText('Only the about line changes.')).toBeVisible()

  // Yeni seçilen adda desen kuralı geçerliliğini korur
  await page.goto('settings/profile')
  await page.getByLabel('Username').fill('yeni ad')
  await page.getByRole('button', { name: 'Save changes' }).click()
  await expect(page.locator('#profile-username-error')).toHaveText(
    'Username can only contain letters, digits, underscores, and dots.',
  )
})

test('profil fotoğrafı yükleme ve kaldırma hem profilde hem üst barda görünür', async ({
  page,
}) => {
  const { username } = await registerFreshUser(page, 'avatar')

  await page.goto('settings/profile')
  const uploadResponse = page.waitForResponse(
    (r) => r.request().method() === 'PUT' && r.url().endsWith('/users/me/avatar'),
  )
  await page.locator('#avatar-upload-input').setInputFiles({
    name: 'avatar.png',
    mimeType: 'image/png',
    buffer: PNG_16X16,
  })
  expect((await uploadResponse).status()).toBe(200)

  await expect(page.getByRole('button', { name: 'Remove photo' })).toBeVisible()
  await expect(nav(page).locator('img')).toHaveAttribute('src', /^data:image\//)

  await page.goto('profile')
  const profileImg = page
    .getByRole('main')
    .getByRole('img', { name: `${username}'s profile photo` })
  await expect(profileImg).toHaveAttribute('src', /^data:image\//)

  await page.goto('settings/profile')
  const deleteResponse = page.waitForResponse(
    (r) =>
      r.request().method() === 'DELETE' && r.url().endsWith('/users/me/avatar'),
  )
  await page.getByRole('button', { name: 'Remove photo' }).click()
  expect((await deleteResponse).status()).toBe(204)

  await expect(page.getByRole('button', { name: 'Remove photo' })).toHaveCount(0)
  await expect(nav(page).locator('img')).toHaveCount(0)

  await page.goto('profile')
  await expect(
    page
      .getByRole('main')
      .getByRole('img', { name: `${username}'s profile photo` }),
  ).toHaveCount(0)
})

test('profil ve liste değişiklikleri sayfa yenilenince korunur', async ({
  page,
}) => {
  await registerFreshUser(page, 'persist')

  await page.goto('settings/profile')
  await page.getByLabel('Display name').fill('Persisted Viewer')
  await page.getByLabel('About').fill('Saved across browser reload.')
  await page.getByRole('button', { name: 'Save changes' }).click()

  await expect(
    page.getByRole('heading', { level: 1, name: 'Persisted Viewer' }),
  ).toBeVisible()

  await page.getByRole('button', { name: 'New list' }).click()
  const dialog = page.getByRole('dialog', { name: 'New list' })
  await dialog.getByLabel('Name').fill('Weekend Queue')
  await dialog.getByRole('radio', { name: 'Public' }).check()
  const created = page.waitForResponse(
    (r) => r.request().method() === 'POST' && r.url().endsWith('/lists'),
  )
  await dialog.getByRole('button', { name: 'Create list' }).click()
  expect((await created).status()).toBe(201)

  await page.getByRole('radio', { name: 'Lists' }).click()
  await expect(
    page.getByRole('heading', { level: 3, name: 'Weekend Queue' }),
  ).toBeVisible()

  await page.reload()
  await expect(
    page.getByRole('heading', { level: 1, name: 'Persisted Viewer' }),
  ).toBeVisible()
  await expect(page.getByText('Saved across browser reload.')).toBeVisible()
  await expect(
    page.getByRole('heading', { level: 3, name: 'Weekend Queue' }),
  ).toBeVisible()
})
