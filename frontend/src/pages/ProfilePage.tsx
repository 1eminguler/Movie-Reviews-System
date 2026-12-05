import { useAuth } from '../auth/useAuth.ts'
import ProfileView from '../components/profile/ProfileView.tsx'

export default function ProfilePage() {
  const { user } = useAuth()
  return <ProfileView username={user?.username} />
}
