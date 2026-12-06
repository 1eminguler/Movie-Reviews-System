import axios from 'axios'

// Backend tarafından dönen Türkçe hata mesajlarının İngilizce karşılıkları
const ERROR_TRANSLATIONS: Record<string, string> = {
  'Kullanıcı adı veya şifre hatalı': 'Incorrect username or password',
  'Bu kullanıcı adı zaten kullanımda': 'That username is already taken',
  'Bu email zaten kullanımda': 'That email is already registered',
  'Kullanıcı adı veya email zaten kullanımda':
    'That username or email is already registered',
  'Film bulunamadı': 'Movie not found',
  'Bu filme zaten yorum yaptınız': "You've already reviewed this movie",
  'Yorum bulunamadı': 'Review not found',
  'Geçersiz veya süresi dolmuş token': 'Your session has expired. Sign in again',
  'Kullanıcı bulunamadı': 'User not found',
  'Liste bulunamadı': 'List not found',
  'Bu isimde bir listeniz zaten var': 'You already have a list with this name.',
  'Yerleşik listeler silinemez': 'Built-in lists cannot be deleted',
  'Film zaten bu listede': 'This film is already in the list',
  'Film bu listede değil': 'This film is not in this list',
  'Desteklenmeyen dosya türü': 'Please upload a JPEG, PNG, or WebP image.',
  'Dosya çok büyük': 'Image is too large (max 2 MB).',
  'Bu kullanıcı adı kullanılamaz': "That username can't be used",
}

// Backend 422 yanıtında detail "alan: neden" biçimindedir (ör. "email: geçerli bir email adresi değil")
const VALIDATION_DETAIL = /^([A-Za-z_][\w.]*): (.+)$/

// Doğrulama hatasında alana özgü İngilizce mesaj; listede yoksa alan adıyla genel mesaj kurulur
const FIELD_MESSAGES: Record<string, string> = {
  email: 'Please enter a valid email address.',
}

const FIELD_LABELS: Record<string, string> = {
  username: 'username',
  password: 'password',
  display_name: 'display name',
  bio: 'about text',
  name: 'list name',
  description: 'description',
  rating: 'rating',
  review_text: 'review',
}

function parseValidationDetail(detail: unknown): { field: string; reason: string } | null {
  if (typeof detail !== 'string') return null
  const match = VALIDATION_DETAIL.exec(detail)
  return match ? { field: match[1], reason: match[2] } : null
}

function getValidationMessage(detail: unknown): string {
  const parsed = parseValidationDetail(detail)
  if (parsed) {
    const translated = ERROR_TRANSLATIONS[parsed.reason]
    if (translated) return translated
    if (FIELD_MESSAGES[parsed.field]) return FIELD_MESSAGES[parsed.field]
    const label = FIELD_LABELS[parsed.field]
    if (label) return `Please check the ${label}.`
  }
  return 'Some of the details are not valid. Check them and try again.'
}

// 422 yanıtındaki hatalı alanın adı; formlar bu alanı işaretlemek için kullanır
export function getValidationField(error: unknown): string | undefined {
  if (!axios.isAxiosError(error) || error.response?.status !== 422) return undefined
  return parseValidationDetail(error.response.data?.detail)?.field
}

export function getErrorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const status = error.response?.status
    const detail = error.response?.data?.detail

    if (typeof detail === 'string') {
      if (ERROR_TRANSLATIONS[detail]) {
        return ERROR_TRANSLATIONS[detail]
      }
      if (status === 422) {
        return getValidationMessage(detail)
      }
      return detail
    }

    if (status === 422) {
      return getValidationMessage(detail)
    }

    if (status === 413) {
      return 'Image is too large.'
    }

    if (!error.response) {
      if (error.code === 'ECONNABORTED') {
        return 'The server took too long to respond. Try again in a moment.'
      }
      return "Can't reach the server"
    }
  }
  return 'Something went wrong'
}

export function getErrorStatus(error: unknown): number | undefined {
  if (axios.isAxiosError(error)) {
    return error.response?.status
  }
  return undefined
}
