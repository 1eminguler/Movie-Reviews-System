import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { returnStateFor } from './returnPath.ts'
import { useAuth } from './useAuth.ts'

export default function ProtectedRoute() {
  const { isAuthenticated, isLoading } = useAuth()
  const location = useLocation()

  if (isLoading) {
    return <p className="px-[clamp(16px,2.5vw,48px)] py-10 text-mute">Loading…</p>
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace state={returnStateFor(location)} />
  }

  return <Outlet />
}
