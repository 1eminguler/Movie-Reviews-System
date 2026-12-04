import type { Location } from 'react-router-dom'

const AUTH_PATHS = ['/login', '/register']

// Giriş/kayıt sayfasına gelirken bırakılan "geri dönülecek sayfa" bilgisi.
// Uygulama adres metni (string) bırakır; Location nesnesi biçimi de güvenle okunur.
export interface ReturnState {
  from?: string | Partial<Pick<Location, 'pathname' | 'search' | 'hash'>>
}

// Bir sayfanın adresini (yol + sorgu + çapa) geri dönüş bilgisi olarak hazırlar.
// Giriş/kayıt sayfasının kendisindeyken eldeki geri dönüş bilgisi korunur.
export function returnStateFor(
  location: Pick<Location, 'pathname' | 'search' | 'hash' | 'state'>,
): ReturnState {
  if (AUTH_PATHS.includes(location.pathname)) {
    return { from: getReturnPath(location.state) }
  }
  return { from: `${location.pathname}${location.search}${location.hash}` }
}

// Giriş ya da kayıttan sonra gidilecek adres. Bilgi yoksa, bozuksa ya da yine
// giriş/kayıt sayfasını gösteriyorsa ana sayfaya dönülür.
export function getReturnPath(state: unknown): string {
  const from = (state as ReturnState | null | undefined)?.from
  let path: string | undefined
  if (typeof from === 'string') {
    path = from
  } else if (from && typeof from.pathname === 'string') {
    path = `${from.pathname}${from.search ?? ''}${from.hash ?? ''}`
  }
  // Yalnızca uygulama içi yollar: başka siteye ya da '//host' biçimine yönlendirme yok
  if (!path || !path.startsWith('/') || path.startsWith('//')) {
    return '/'
  }
  const pathname = path.split(/[?#]/)[0]
  if (AUTH_PATHS.includes(pathname)) {
    return '/'
  }
  return path
}
