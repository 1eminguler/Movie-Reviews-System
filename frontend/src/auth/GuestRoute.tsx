import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { getReturnPath } from './returnPath.ts'
import { useAuth } from './useAuth.ts'

export default function GuestRoute() {
  const { isAuthenticated, isLoading } = useAuth()
  const location = useLocation()

  if (isLoading) {
    return <p className="px-[clamp(16px,2.5vw,48px)] py-10 text-mute">Loading…</p>
  }

  // Oturum açılır açılmaz bu yönlendirme formdan önce çalışır; bu yüzden ana sayfaya değil,
  // kullanıcının giriş sayfasına geldiği sayfaya döner
  if (isAuthenticated) {
    return <Navigate to={getReturnPath(location.state)} replace />
  }

  return <Outlet />
}
