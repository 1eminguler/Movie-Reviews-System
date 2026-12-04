import type { DirectorSearch, MovieFilters, PageParams } from '../types.ts'

const norm = (username: string) => username.trim().toLowerCase()

export const queryKeys = {
  me: ['me'] as const,
  movies: {
    all: ['movies'] as const,
    list: (filters: MovieFilters) => ['movies', 'list', filters] as const,
    detail: (id: number) => ['movies', 'detail', id] as const,
  },
  genres: ['genres'] as const,
  directors: (params: DirectorSearch) => ['directors', params] as const,
  reviews: {
    movie: (movieId: number, params: PageParams) =>
      ['reviews', 'movie', movieId, params] as const,
    movieAll: (movieId: number) => ['reviews', 'movie', movieId] as const,
    mine: (movieId: number) => ['reviews', 'mine', movieId] as const,
    mineAll: ['reviews', 'mine'] as const,
    myList: (params: PageParams) => ['reviews', 'my-list', params] as const,
    myListAll: ['reviews', 'my-list'] as const,
  },
  sentimentSummary: (movieId: number) =>
    ['sentiment-summary', movieId] as const,
  users: {
    all: ['users'] as const,
    profile: (username: string) => ['users', 'profile', norm(username)] as const,
    reviewsAll: ['users', 'reviews'] as const,
    reviewsOfUser: (username: string) => ['users', 'reviews', norm(username)] as const,
    reviews: (username: string, params: PageParams) =>
      ['users', 'reviews', norm(username), params] as const,
  },
  lists: {
    all: ['lists'] as const,
    ofUser: (username: string) => ['lists', 'user', norm(username)] as const,
    detailAll: (id: number) => ['lists', 'detail', id] as const,
    detail: (id: number, params: PageParams) => ['lists', 'detail', id, params] as const,
    myForMovieAll: ['lists', 'my-for-movie'] as const,
    myForMovie: (movieId: number) => ['lists', 'my-for-movie', movieId] as const,
  },
}
