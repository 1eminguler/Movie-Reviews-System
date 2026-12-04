import { useParams } from 'react-router-dom'
import ProfileView from '../components/profile/ProfileView.tsx'

export default function UserProfilePage() {
  const { username } = useParams<{ username: string }>()
  return <ProfileView username={username} />
}
