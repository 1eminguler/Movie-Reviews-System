import { lazy } from 'react'

// Her sayfa kendi parçasında; yalnızca o rotaya gidildiğinde indirilir
export const HomePage = lazy(() => import('./pages/HomePage.tsx'))
export const AuthPage = lazy(() => import('./pages/AuthPage.tsx'))
export const EditProfilePage = lazy(() => import('./pages/EditProfilePage.tsx'))
export const ListPage = lazy(() => import('./pages/ListPage.tsx'))
export const MovieDetailPage = lazy(() => import('./pages/MovieDetailPage.tsx'))
export const MoviesPage = lazy(() => import('./pages/MoviesPage.tsx'))
export const NotFoundPage = lazy(() => import('./pages/NotFoundPage.tsx'))
export const ProfilePage = lazy(() => import('./pages/ProfilePage.tsx'))
export const UserProfilePage = lazy(() => import('./pages/UserProfilePage.tsx'))
