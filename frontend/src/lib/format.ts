import type { Movie } from '../types.ts'

export function formatRuntime(minutes: number | null): string | null {
  if (!minutes || minutes <= 0) return null
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  if (h === 0) return `${m}m`
  if (m === 0) return `${h}h`
  return `${h}h ${m}m`
}

export function releaseYear(movie: Movie): string | null {
  return movie.release_date ? movie.release_date.slice(0, 4) : null
}

// Alıntı için tek satıra indirir; Markdown işaretleri önce ayıklanır
export function trimQuote(text: string, maxLength = 180): string {
  const cleaned = toPlainText(text).replace(/\s+/g, ' ').trim()
  if (cleaned.length <= maxLength) return cleaned
  const sliced = cleaned.slice(0, maxLength)
  const lastSpace = sliced.lastIndexOf(' ')
  const cut = lastSpace > maxLength * 0.6 ? sliced.slice(0, lastSpace) : sliced
  return `${cut}…`
}

const HTML_ENTITIES: Record<string, string> = {
  amp: '&',
  lt: '<',
  gt: '>',
  quot: '"',
  apos: "'",
  nbsp: ' ',
  hellip: '…',
  mdash: '—',
  ndash: '–',
  rsquo: '’',
  lsquo: '‘',
  rdquo: '”',
  ldquo: '“',
}

function decodeEntities(text: string): string {
  return text.replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, (match, code: string) => {
    if (code[0] === '#') {
      const value = code[1].toLowerCase() === 'x' ? parseInt(code.slice(2), 16) : parseInt(code.slice(1), 10)
      return Number.isFinite(value) ? String.fromCodePoint(value) : match
    }
    return HTML_ENTITIES[code.toLowerCase()] ?? match
  })
}

// TMDB'den gelen yorumlar Markdown ve yer yer HTML içerir (## başlık, **kalın**, [bağlantı](url), <br>).
// Arayüz yorumu düz metin gösterdiği için bu işaretler ayıklanır; satır sonları korunur.
export function toPlainText(text: string): string {
  const lines = decodeEntities(text)
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<\/p>\s*<p[^>]*>/gi, '\n\n')
    .replace(/<[^>]+>/g, '')
    .replace(/\r\n?/g, '\n')
    .split('\n')
    .map((line) =>
      line
        .replace(/^\s{0,3}#{1,6}\s+/, '') // başlık
        .replace(/^\s{0,3}>\s?/, '') // alıntı
        .replace(/^\s{0,3}([-*_])(\s*\1){2,}\s*$/, '') // yatay çizgi
        .replace(/^\s*[-*+]\s+/, '• ') // madde işareti
        .replace(/!\[[^\]]*\]\([^)]*\)/g, '') // görsel
        .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1') // bağlantı
        .replace(/`([^`]+)`/g, '$1') // satır içi kod
        .replace(/(\*{1,3})(?=\S)(.+?)(?<=\S)\1/g, '$2') // *italik*, **kalın**
        .replace(/(?<!\w)(_{1,3})(?=\S)(.+?)(?<=\S)\1(?!\w)/g, '$2') // _italik_ (kelime içi _ korunur)
        .replace(/\*{2,}|(?<!\w)_{2,}(?!\w)/g, '') // eşi kalmamış ** / __
        .replace(/~~(.+?)~~/g, '$1') // üstü çizili
        .trimEnd(),
    )
  return lines
    .join('\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
}
