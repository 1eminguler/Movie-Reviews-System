import { expect, test } from '@playwright/test'
import { movieByTitle, uniqueUsername } from './demo-data.ts'

const nav = (page: import('@playwright/test').Page) =>
  page.getByRole('navigation', { name: 'Primary navigation' })

async function registerFreshUser(
  page: import('@playwright/test').Page,
  prefix: string,
) {
  const username = uniqueUsername(prefix)
  await page.goto('register')
  await page.getByLabel('Username').fill(username)
  await page.getByLabel('Email').fill(`${username}@example.com`)
  await page.getByLabel('Password').fill('e2e-password-123')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(nav(page).getByRole('link', { name: username })).toBeVisible()
  return username
}

test('yeni kullanıcıda yerleşik listeler bulunur, liste oluşturulup film eklenir ve çıkarılır', async ({
  page,
}) => {
  await registerFreshUser(page, 'listuser')
  const movie = movieByTitle('The Batman')

  await page.goto('profile?tab=lists')
  const listsSection = page.getByRole('region', { name: 'Lists' })
  await expect(
    listsSection.getByRole('heading', { level: 3, name: 'Watched' }),
  ).toBeVisible()
  await expect(
    listsSection.getByRole('heading', { level: 3, name: 'Watchlist' }),
  ).toBeVisible()

  await page.getByRole('button', { name: 'New list' }).first().click()
  const dialog = page.getByRole('dialog', { name: 'New list' })
  await dialog.getByLabel('Name').fill('Sci-Fi Essentials')
  await dialog.getByRole('radio', { name: 'Public' }).check()
  const createRes = page.waitForResponse(
    (r) => r.request().method() === 'POST' && r.url().endsWith('/lists'),
  )
  await dialog.getByRole('button', { name: 'Create list' }).click()
  expect((await createRes).status()).toBe(201)

  await expect(
    listsSection.getByRole('heading', { level: 3, name: 'Sci-Fi Essentials' }),
  ).toBeVisible()

  await page.goto(`movies/${movie.id}`)
  await page.getByRole('button', { name: 'Add to list' }).click()
  const menu = page.getByRole('dialog', { name: 'Save to a list' })
  const addRes = page.waitForResponse(
    (r) => r.request().method() === 'POST' && /\/lists\/\d+\/items$/.test(r.url()),
  )
  await menu.getByLabel('Sci-Fi Essentials').check()
  expect((await addRes).status()).toBe(201)

  await expect(
    page.getByRole('button', { name: /In 1 list/ }),
  ).toBeVisible()

  await page.goto('profile?tab=lists')
  await page.getByRole('link', { name: /Sci-Fi Essentials/ }).click()
  await expect(page).toHaveURL(/\/lists\/\d+$/)
  await expect(
    page.getByRole('heading', { level: 1, name: 'Sci-Fi Essentials' }),
  ).toBeVisible()
  await expect(
    page.getByRole('main').getByRole('link', { name: new RegExp(movie.title) }),
  ).toBeVisible()

  const removeRes = page.waitForResponse(
    (r) =>
      r.request().method() === 'DELETE' &&
      r.url().endsWith(`/items/${movie.id}`),
  )
  await page
    .getByRole('button', {
      name: `Remove ${movie.title} from Sci-Fi Essentials`,
    })
    .click()
  expect((await removeRes).status()).toBe(204)

  await expect(
    page.getByRole('heading', { name: 'This list is empty.' }),
  ).toBeVisible()
})

test('özel liste yalnızca sahibine görünür, çıkış yapınca bulunamadı döner', async ({
  page,
}) => {
  const username = await registerFreshUser(page, 'privuser')

  await page.goto('profile?tab=lists')
  await page.getByRole('button', { name: 'New list' }).first().click()
  const dialog = page.getByRole('dialog', { name: 'New list' })
  await dialog.getByLabel('Name').fill('Secret Vault')
  await dialog.getByRole('radio', { name: 'Private' }).check()
  const createRes = page.waitForResponse(
    (r) => r.request().method() === 'POST' && r.url().endsWith('/lists'),
  )
  await dialog.getByRole('button', { name: 'Create list' }).click()
  expect((await createRes).status()).toBe(201)

  const vaultCard = page
    .getByRole('region', { name: 'Lists' })
    .locator('article')
    .filter({ hasText: 'Secret Vault' })
  await expect(vaultCard.getByRole('img', { name: 'Private' })).toBeVisible()

  await vaultCard.getByRole('link').click()
  await expect(page).toHaveURL(/\/lists\/\d+$/)
  const privateListUrl = page.url()
  await expect(page.getByText('Private', { exact: true })).toBeVisible()

  await nav(page).getByRole('button', { name: 'Sign out' }).click()
  await expect(nav(page).getByRole('link', { name: 'Sign in' })).toBeVisible()

  await page.goto(privateListUrl)
  await expect(
    page.getByRole('heading', { level: 1, name: 'List not found' }),
  ).toBeVisible()

  await page.goto(`u/${username}?tab=lists`)
  // Listeler yüklendikten sonra denetlenir: yeni kullanıcının herkese açık listesi yok
  await expect(page.getByText('No public lists yet.')).toBeVisible()
  await expect(page.getByText('Secret Vault')).toHaveCount(0)
})
