import { expect, test } from '@playwright/test'
import { expectMovieCards, genres, movieByTitle, movies, sortMovies } from './demo-data.ts'

// Film listesinin varsayılan sırası: en çok yorumlanan önce
const byDefault = (list = movies) => sortMovies(list, 'review_count', 'desc')

test('film listesi varsayılan sırayla ilk sayfayı gösterir', async ({ page }) => {
  await page.goto('movies')

  await expect(page.getByRole('heading', { level: 1, name: 'Movies' })).toBeVisible()
  await expectMovieCards(page, byDefault())
  await expect(page.getByRole('navigation', { name: 'Pagination' })).toBeVisible()
})

test('üst bardaki arama sonucu daraltır', async ({ page }) => {
  const term = 'batman'
  const expected = byDefault(movies.filter((m) => m.title.toLowerCase().includes(term)))
  expect(expected.length).toBeGreaterThan(0)

  await page.goto('movies')
  await expectMovieCards(page, byDefault())

  const search = page.getByRole('searchbox', { name: 'Search movies' })
  await search.fill(term)
  await search.press('Enter')

  await expect(page).toHaveURL(/[?&]search=batman/)
  await expect(page.getByText(`for “${term}”`)).toBeVisible()
  await expectMovieCards(page, expected)
})

test('sonuçsuz arama boş durumu gösterir, sıfırlama listeyi geri getirir', async ({ page }) => {
  const term = 'zzzz-yok'
  expect(movies.some((m) => m.title.toLowerCase().includes(term))).toBe(false)

  await page.goto(`movies?search=${term}`)

  await expect(page.getByRole('heading', { name: 'No films match your filters' })).toBeVisible()
  await page.getByRole('button', { name: 'Reset filters' }).click()
  await expectMovieCards(page, byDefault())
})

test('tür filtresi listeyi o türün filmlerine indirir', async ({ page }) => {
  const genre = genres.find((g) => g.name === 'Animation')!
  const expected = byDefault(movies.filter((m) => m.genre_ids.includes(genre.id)))

  await page.goto('movies')
  const button = page.getByRole('button', { name: genre.name, exact: true })
  await button.click()

  await expect(button).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('heading', { level: 1, name: genre.name })).toBeVisible()
  await expect(page).toHaveURL(new RegExp(`genre_id=${genre.id}`))
  await expectMovieCards(page, expected)
})

test('yaş sınırı filtresi (More filters) listeyi değiştirir', async ({ page }) => {
  const expected = byDefault(movies.filter((m) => m.certification === 'R'))

  await page.goto('movies')
  await page.getByRole('button', { name: 'More filters' }).click()
  const drawer = page.getByRole('dialog', { name: 'More filters' })
  await drawer.getByRole('button', { name: 'R', exact: true }).click()
  await drawer.getByRole('button', { name: 'Close filters' }).click()

  await expect(page).toHaveURL(/certification=R/)
  await expectMovieCards(page, expected)
})

test('sıralama ve yön değişince sıra değişir', async ({ page }) => {
  await page.goto('movies')
  const sort = page.getByRole('combobox', { name: 'Sort by' })

  await sort.selectOption({ label: 'Title' })
  await expect(page).toHaveURL(/sort=title/)
  await expectMovieCards(page, sortMovies(movies, 'title', 'desc'))

  await page.getByRole('button', { name: 'Descending order, switch to ascending' }).click()
  await expect(page).toHaveURL(/order=asc/)
  await expectMovieCards(page, sortMovies(movies, 'title', 'asc'))

  await sort.selectOption({ label: 'Highest rated' })
  await expectMovieCards(page, sortMovies(movies, 'avg_rating', 'asc'))

  await page.getByRole('button', { name: 'Ascending order, switch to descending' }).click()
  await expectMovieCards(page, sortMovies(movies, 'avg_rating', 'desc'))

  await sort.selectOption({ label: 'Release date' })
  await expectMovieCards(page, sortMovies(movies, 'release_date', 'desc'))
})

// Not: demo verisinde her filmin 6 yorumu olduğu için bu sıra ham ortalamayla aynı çıkar;
// az yorumlu filmlerin geriye düşmesi backend testlerinde (sort=weighted_rating) denetlenir.
test('ağırlıklı puan sıralaması seçilince URL ve sıra güncellenir', async ({ page }) => {
  await page.goto('movies')
  await page.getByRole('combobox', { name: 'Sort by' }).selectOption({ label: 'Top rated (weighted)' })
  await expect(page).toHaveURL(/sort=weighted_rating/)
  await expectMovieCards(page, sortMovies(movies, 'weighted_rating', 'desc'))
})

test('sayfalama ikinci sayfayı gösterir', async ({ page }) => {
  const expected = byDefault()
  expect(expected.length).toBeGreaterThan(24)

  await page.goto('movies')
  await page.getByRole('button', { name: 'Next page' }).click()

  await expect(page).toHaveURL(/page=2/)
  await expectMovieCards(page, expected.slice(24))
})

test('yönetmen filtresi arama ile seçilir ve listeyi daraltır', async ({ page }) => {
  // Demo verisinde en çok filmi olan yönetmenlerden biri
  const directorName = 'Christopher Nolan'
  const sample = movies.find((m) => m.director_names.includes(directorName))!
  const directorId = sample.director_ids[sample.director_names.indexOf(directorName)]
  const expected = byDefault(movies.filter((m) => m.director_ids.includes(directorId)))
  expect(expected.length).toBeGreaterThan(1)

  await page.goto('movies')
  await page.getByRole('button', { name: 'More filters' }).click()
  const drawer = page.getByRole('dialog', { name: 'More filters' })

  await drawer.getByLabel('Director').fill('nolan')
  // Sonuç klavyeyle seçilir
  await drawer.getByRole('button', { name: directorName, exact: true }).focus()
  await page.keyboard.press('Enter')

  await expect(drawer.getByText(directorName, { exact: true })).toBeVisible()
  await expect(drawer.getByRole('button', { name: 'Remove director filter' })).toBeVisible()
  await drawer.getByRole('button', { name: 'Close filters' }).click()

  await expect(page).toHaveURL(new RegExp(`director_id=${directorId}`))
  await expectMovieCards(page, expected)
})

test('dil filtresi seçilince URL ve film listesi güncellenir', async ({ page }) => {
  const expected = byDefault(movies.filter((m) => m.original_language === 'it'))
  expect(expected.length).toBeGreaterThan(0)

  await page.goto('movies')
  await page.getByRole('button', { name: 'More filters' }).click()
  const drawer = page.getByRole('dialog', { name: 'More filters' })

  await drawer.getByLabel('Language').selectOption('it')
  await drawer.getByRole('button', { name: 'Close filters' }).click()

  await expect(page).toHaveURL(/language=it/)
  await expectMovieCards(page, expected)
})

test('URL üzerinden director_id ile açılınca çekmecedeki rozet yönetmen adını gösterir', async ({ page }) => {
  const sample = movieByTitle('Parasite')
  const directorId = sample.director_ids[0]
  const directorName = sample.director_names[0]

  await page.goto(`movies?director_id=${directorId}`)
  await page.getByRole('button', { name: 'More filters' }).click()
  const drawer = page.getByRole('dialog', { name: 'More filters' })

  await expect(drawer.getByText(directorName, { exact: true })).toBeVisible()
  await expect(drawer.getByRole('button', { name: 'Remove director filter' })).toBeVisible()
})
