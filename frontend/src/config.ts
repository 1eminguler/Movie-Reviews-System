export const API_URL = (import.meta.env.VITE_API_URL ?? 'http://localhost:8000').replace(/\/+$/, '')

export const TMDB_IMAGE_BASE = 'https://image.tmdb.org/t/p'

// Demo modu: backend yerine tarayıcı içindeki örnek veri (e2e testleri bu modda derlenir; Pages yayını gerçek backend'e bağlıdır)
export const IS_DEMO = import.meta.env.VITE_USE_MOCK === 'true'
