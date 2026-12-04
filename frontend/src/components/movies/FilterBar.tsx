import { useEffect, useState } from 'react'
import { useDirectors, useGenres } from '../../hooks/useMovies.ts'
import {
  CERTIFICATIONS,
  type Certification,
  type Director,
  type MovieFilters,
} from '../../types.ts'

// TMDB'deki yaygın orijinal dil kodları ('cn' Kantonca için TMDB'ye özeldir)
const LANGUAGE_CODES = [
  'en', 'fr', 'es', 'de', 'it', 'ja', 'ko', 'zh', 'cn', 'hi',
  'ru', 'pt', 'sv', 'da', 'no', 'fi', 'nl', 'pl', 'tr', 'fa',
  'ar', 'th', 'he',
] as const

const languageNames = new Intl.DisplayNames(['en'], { type: 'language' })

const LANGUAGE_OPTIONS = LANGUAGE_CODES.map((code) => ({
  code,
  label: code === 'cn' ? 'Cantonese' : (languageNames.of(code) ?? code),
})).sort((a, b) => a.label.localeCompare(b.label, 'en'))

interface FilterBarProps {
  filters: MovieFilters
  onFiltersChange: (newFilters: MovieFilters) => void
  onReset?: () => void
  className?: string
  showGenres?: boolean
  directorName?: string
}

export default function FilterBar({
  filters,
  onFiltersChange,
  onReset,
  className = '',
  showGenres = true,
  directorName,
}: FilterBarProps) {
  const { data: genres = [] } = useGenres()
  const [searchInput, setSearchInput] = useState(filters.search ?? '')
  const [prevSearchFilter, setPrevSearchFilter] = useState(filters.search ?? '')

  const [directorInput, setDirectorInput] = useState('')
  const [debouncedDirectorSearch, setDebouncedDirectorSearch] = useState('')
  const [selectedDirector, setSelectedDirector] = useState<{
    id: number
    name: string
  } | null>(null)

  // URL arama parametresi değiştiğinde yerel girdi değerini eşitle
  if ((filters.search ?? '') !== prevSearchFilter) {
    setPrevSearchFilter(filters.search ?? '')
    setSearchInput(filters.search ?? '')
  }

  // Arama metni değişiminde 300ms gecikme ile filtreyi güncelle
  useEffect(() => {
    const timer = setTimeout(() => {
      const trimmed = searchInput.trim()
      if ((filters.search ?? '') !== trimmed) {
        onFiltersChange({
          ...filters,
          search: trimmed || undefined,
          page: 1,
        })
      }
    }, 300)
    return () => clearTimeout(timer)
  }, [searchInput, filters, onFiltersChange])

  // Yönetmen arama metnini 300ms geciktir
  useEffect(() => {
    const trimmed = directorInput.trim()
    if (trimmed.length < 2) return undefined
    const timer = setTimeout(() => {
      setDebouncedDirectorSearch(trimmed)
    }, 300)
    return () => clearTimeout(timer)
  }, [directorInput])

  const shouldQueryDirectors =
    directorInput.trim().length >= 2 && debouncedDirectorSearch.length >= 2
  const directorsQuery = useDirectors(
    { search: debouncedDirectorSearch, limit: 8 },
    shouldQueryDirectors,
  )

  const handleDirectorSelect = (director: Director) => {
    setSelectedDirector({ id: director.id, name: director.name })
    setDirectorInput('')
    setDebouncedDirectorSearch('')
    onFiltersChange({ ...filters, director_id: director.id, page: 1 })
  }

  const handleDirectorClear = () => {
    setSelectedDirector(null)
    onFiltersChange({ ...filters, director_id: undefined, page: 1 })
  }

  const resolvedDirectorName =
    filters.director_id !== undefined
      ? ((selectedDirector?.id === filters.director_id
          ? selectedDirector.name
          : undefined) ??
        directorName ??
        `Director #${filters.director_id}`)
      : undefined

  const handleGenreSelect = (genreId: number | undefined) => {
    onFiltersChange({ ...filters, genre_id: genreId, page: 1 })
  }

  const handleCertificationToggle = (cert: Certification) => {
    const next = filters.certification === cert ? undefined : cert
    onFiltersChange({ ...filters, certification: next, page: 1 })
  }

  const handleNumberChange = (
    key: 'year_min' | 'year_max' | 'runtime_min' | 'runtime_max',
    val: string,
  ) => {
    const num = val ? Number(val) : undefined
    onFiltersChange({ ...filters, [key]: num, page: 1 })
  }

  const hasActiveFilters = Boolean(
    filters.search ||
      filters.genre_id ||
      filters.director_id ||
      filters.language ||
      filters.certification ||
      filters.year_min ||
      filters.year_max ||
      filters.runtime_min ||
      filters.runtime_max,
  )

  const handleReset = () => {
    setSearchInput('')
    setPrevSearchFilter('')
    setDirectorInput('')
    setDebouncedDirectorSearch('')
    setSelectedDirector(null)
    if (onReset) {
      onReset()
    } else {
      onFiltersChange({
        sort: filters.sort,
        order: filters.order,
        page: 1,
      })
    }
  }

  return (
    <div className={`space-y-6 ${className}`}>
      {/* Arama */}
      <div>
        <label
          htmlFor="filter-search-input"
          className="mb-2 block text-[13px] font-medium text-mute"
        >
          Search
        </label>
        <input
          id="filter-search-input"
          type="search"
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
          placeholder="Search films…"
          className="field"
        />
      </div>

      {/* Yönetmen */}
      <div>
        <label
          htmlFor="filter-director-input"
          className="mb-2 block text-[13px] font-medium text-mute"
        >
          Director
        </label>
        {resolvedDirectorName && (
          <div className="mb-2 flex flex-wrap gap-1.5">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-ink bg-ink px-3 py-1 text-[13px] font-medium text-night">
              <span>{resolvedDirectorName}</span>
              <button
                type="button"
                onClick={handleDirectorClear}
                aria-label="Remove director filter"
                className="-mr-1.5 grid h-6 w-6 cursor-pointer place-items-center rounded-full text-[15px] leading-none hover:opacity-75"
              >
                ×
              </button>
            </span>
          </div>
        )}
        <input
          id="filter-director-input"
          type="text"
          value={directorInput}
          onChange={(e) => setDirectorInput(e.target.value)}
          placeholder="Search directors…"
          className="field"
        />
        {directorInput.trim().length >= 2 &&
          debouncedDirectorSearch === directorInput.trim() &&
          directorsQuery.data && (
            <div className="mt-2 max-h-48 overflow-y-auto rounded-lg border border-line bg-panel p-1">
              {directorsQuery.data.length === 0 ? (
                <p className="px-2.5 py-2 text-[13px] text-mute">
                  No directors found
                </p>
              ) : (
                <ul aria-label="Director results">
                  {directorsQuery.data.map((director) => (
                    <li key={director.id}>
                      <button
                        type="button"
                        onClick={() => handleDirectorSelect(director)}
                        className="w-full cursor-pointer rounded-md px-2.5 py-1.5 text-left text-[13px] text-ink transition-colors hover:bg-night/60"
                      >
                        {director.name}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
      </div>

      {/* Dil */}
      <div>
        <label
          htmlFor="filter-language-select"
          className="mb-2 block text-[13px] font-medium text-mute"
        >
          Language
        </label>
        <select
          id="filter-language-select"
          value={filters.language ?? ''}
          onChange={(e) =>
            onFiltersChange({
              ...filters,
              language: e.target.value || undefined,
              page: 1,
            })
          }
          className="field cursor-pointer"
        >
          <option value="">Any language</option>
          {LANGUAGE_OPTIONS.map((lang) => (
            <option key={lang.code} value={lang.code}>
              {lang.label}
            </option>
          ))}
        </select>
      </div>

      {/* Tür listesi (tekli seçim) */}
      {showGenres && (
      <div>
        <span className="mb-2 block text-[13px] font-medium text-mute">
          Genre
        </span>
        <ul className="space-y-1 max-h-60 overflow-y-auto pr-1">
          <li>
            <button
              type="button"
              onClick={() => handleGenreSelect(undefined)}
              className={`w-full cursor-pointer text-left py-1 text-[13px] transition-colors ${
                filters.genre_id === undefined
                  ? 'font-medium text-ink'
                  : 'text-mute hover:text-ink'
              }`}
            >
              All genres
            </button>
          </li>
          {genres.map((genre) => {
            const isSelected = filters.genre_id === genre.id
            return (
              <li key={genre.id}>
                <button
                  type="button"
                  onClick={() =>
                    handleGenreSelect(isSelected ? undefined : genre.id)
                  }
                  className={`w-full cursor-pointer text-left py-1 text-[13px] transition-colors ${
                    isSelected
                      ? 'font-medium text-ink'
                      : 'text-mute hover:text-ink'
                  }`}
                >
                  {genre.name}
                </button>
              </li>
            )
          })}
        </ul>
      </div>

      )}

      {/* Yaş sınırı */}
      <div>
        <span className="mb-2 block text-[13px] font-medium text-mute">
          Age rating
        </span>
        <div className="flex flex-wrap gap-1.5">
          {CERTIFICATIONS.map((cert) => {
            const isSelected = filters.certification === cert
            return (
              <button
                key={cert}
                type="button"
                onClick={() => handleCertificationToggle(cert)}
                aria-pressed={isSelected}
                className={`h-10 min-w-12 cursor-pointer rounded-full border px-3.5 text-[14px] font-medium transition-colors ${
                  isSelected
                    ? 'border-ink bg-ink text-night'
                    : 'border-line bg-transparent text-mute hover:border-mute hover:text-ink'
                }`}
              >
                {cert}
              </button>
            )
          })}
        </div>
      </div>

      {/* Yıl aralığı */}
      <div>
        <span className="mb-2 block text-[13px] font-medium text-mute">
          Year
        </span>
        <div className="flex items-center gap-2">
          <input
            type="number"
            min="1900"
            max="2035"
            placeholder="From"
            aria-label="Year from"
            value={filters.year_min ?? ''}
            onChange={(e) => handleNumberChange('year_min', e.target.value)}
            className="field tabular-nums"
          />
          <span className="text-mute" aria-hidden="true">
            –
          </span>
          <input
            type="number"
            min="1900"
            max="2035"
            placeholder="To"
            aria-label="Year to"
            value={filters.year_max ?? ''}
            onChange={(e) => handleNumberChange('year_max', e.target.value)}
            className="field tabular-nums"
          />
        </div>
      </div>

      {/* Süre aralığı */}
      <div>
        <span className="mb-2 block text-[13px] font-medium text-mute">
          Runtime (min)
        </span>
        <div className="flex items-center gap-2">
          <input
            type="number"
            min="1"
            max="600"
            placeholder="Min"
            aria-label="Runtime minimum minutes"
            value={filters.runtime_min ?? ''}
            onChange={(e) => handleNumberChange('runtime_min', e.target.value)}
            className="field tabular-nums"
          />
          <span className="text-mute" aria-hidden="true">
            –
          </span>
          <input
            type="number"
            min="1"
            max="600"
            placeholder="Max"
            aria-label="Runtime maximum minutes"
            value={filters.runtime_max ?? ''}
            onChange={(e) => handleNumberChange('runtime_max', e.target.value)}
            className="field tabular-nums"
          />
        </div>
      </div>

      {/* Filtreleri sıfırla */}
      <button
        type="button"
        onClick={handleReset}
        disabled={!hasActiveFilters}
        className="btn btn-ghost w-full"
      >
        Reset filters
      </button>
    </div>
  )
}
