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
        return 'Please check the highlighted fields'
      }
      return detail
    }

    if (status === 422) {
      return 'Please check the highlighted fields'
    }

    if (status === 413) {
      return 'Image is too large.'
    }

    if (!error.response) {
      if (error.code === 'ECONNABORTED') {
        return 'Request timed out'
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
