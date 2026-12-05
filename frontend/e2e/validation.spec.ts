import { expect, test } from '@playwright/test'

test('kayıt formu hatalı alanları sırayla bildirir', async ({ page }) => {
  await page.goto('register')
  const submit = page.getByRole('button', { name: 'Create account' })
  const username = page.getByLabel('Username')
  const email = page.getByLabel('Email')
  const password = page.getByLabel('Password')

  await username.fill('ab')
  await email.fill('gecerli@example.com')
  await password.fill('yeterince-uzun')
  await submit.click()
  await expect(page.getByRole('alert')).toHaveText('Username must be between 3 and 50 characters.')
  await expect(username).toHaveAttribute('aria-invalid', 'true')

  await username.fill('gecerli_kullanici')
  await email.fill('eposta-degil')
  await submit.click()
  await expect(page.getByRole('alert')).toHaveText('Please enter a valid email address.')
  await expect(email).toHaveAttribute('aria-invalid', 'true')
  await expect(username).toHaveAttribute('aria-invalid', 'false')

  await email.fill('gecerli@example.com')
  await password.fill('kisa')
  await submit.click()
  await expect(page.getByRole('alert')).toHaveText('Password must be at least 8 characters.')
  await expect(password).toHaveAttribute('aria-invalid', 'true')

  // Hiçbiri gönderilmedi: sayfa değişmedi
  await expect(page).toHaveURL(/\/register$/)
})

test('sunucunun reddettiği email alanın altında gösterilir ve alan işaretlenir', async ({ page }) => {
  await page.goto('register')
  const email = page.getByLabel('Email')
  await page.getByLabel('Username').fill(`ozel_alan_${Math.random().toString(36).slice(2, 7)}`)
  await email.fill('kisi@ornek.test')
  await page.getByLabel('Password').fill('yeterince-uzun')
  await page.getByRole('button', { name: 'Create account' }).click()

  await expect(page.getByRole('alert')).toHaveText('Please enter a valid email address.')
  await expect(email).toHaveAttribute('aria-invalid', 'true')
  await expect(page).toHaveURL(/\/register$/)
})

test('giriş formu boş gönderilince doğrulama mesajı gösterir', async ({ page }) => {
  await page.goto('login')
  await page.getByRole('button', { name: 'Sign in' }).click()

  await expect(page.getByRole('alert')).toHaveText('Username must be between 3 and 50 characters.')
  await expect(page.getByLabel('Username')).toHaveAttribute('aria-invalid', 'true')
  await expect(page).toHaveURL(/\/login$/)
})

test('kayıtlı kullanıcı adıyla kayıt sunucu hatasını gösterir', async ({ page }) => {
  await page.goto('register')
  await page.getByLabel('Username').fill('demo')
  await page.getByLabel('Email').fill('baska@example.com')
  await page.getByLabel('Password').fill('yeterince-uzun')
  await page.getByRole('button', { name: 'Create account' }).click()

  await expect(page.getByRole('alert')).toHaveText('That username is already taken')
  await expect(page).toHaveURL(/\/register$/)
})
