import { Link } from 'react-router-dom'
import type { PublicUser } from '../../types.ts'
import BorderGlow from '../bits/BorderGlow.tsx'
import { FadeUp, RiseWords } from '../motion/Reveal.tsx'
import Avatar from './Avatar.tsx'

function formatMonthYear(iso: string): string {
  try {
    return new Intl.DateTimeFormat('en-US', {
      month: 'long',
      year: 'numeric',
    }).format(new Date(iso))
  } catch {
    return iso
  }
}

interface ProfileHeaderProps {
  profile: PublicUser
  isOwner: boolean
  onNewList: () => void
}

export default function ProfileHeader({
  profile,
  isOwner,
  onNewList,
}: ProfileHeaderProps) {
  const headingText = profile.display_name || profile.username

  return (
    <header className="page-gutter pb-8 pt-10 md:pt-14">
      <div className="grid grid-cols-1 items-center gap-6 md:grid-cols-[auto_minmax(0,1fr)] md:gap-10">
        <div className="w-fit">
          <BorderGlow
            backgroundColor="#1c1c22"
            glowColor="352 78 62"
            colors={['#e63950', '#f4efe6', '#9e1f33']}
            borderRadius={999}
            glowRadius={28}
            glowIntensity={0.85}
            edgeSensitivity={28}
            fillOpacity={0.2}
            animated={false}
            className="w-fit rounded-full"
          >
            <Avatar
              url={profile.avatar_url}
              name={headingText}
              sizeClass="h-[clamp(120px,14vw,184px)] w-[clamp(120px,14vw,184px)]"
              textClass="text-[clamp(40px,4.8vw,64px)]"
            />
          </BorderGlow>
        </div>

        <div className="min-w-0">
          <div className="flex flex-col gap-5 lg:flex-row lg:items-start lg:justify-between lg:gap-4">
            <h1 className="font-display min-w-0 lg:flex-1 text-[clamp(44px,8vw,128px)] leading-[0.9] text-ink [overflow-wrap:anywhere] sm:text-[clamp(56px,8vw,128px)]">
              <RiseWords key={headingText} text={headingText} />
            </h1>

            {isOwner && (
              <div className="order-last flex shrink-0 flex-wrap items-center gap-2.5 lg:order-none lg:pt-1">
                <Link
                  to="/settings/profile"
                  className="btn btn-ghost btn-sm min-h-[44px]"
                >
                  Edit profile
                </Link>
                <button
                  type="button"
                  onClick={onNewList}
                  className="btn btn-primary btn-sm min-h-[44px]"
                >
                  New list
                </button>
              </div>
            )}
          </div>

          <FadeUp delay={0.18}>
            <p className="mt-4 text-[15px] text-mute">
              @{profile.username} · Joined {formatMonthYear(profile.created_at)}
            </p>
          </FadeUp>

          {profile.bio ? (
            <FadeUp delay={0.26}>
              <p className="font-display quote-text mt-4 max-w-[60ch] text-[clamp(20px,1.6vw,24px)] italic leading-snug text-ink/90">
                {profile.bio}
              </p>
            </FadeUp>
          ) : (
            isOwner && (
              <FadeUp delay={0.26}>
                <Link
                  to="/settings/profile"
                  className="mt-3 inline-block text-[14px] text-mute underline-offset-4 hover:text-ink hover:underline"
                >
                  Add an about line
                </Link>
              </FadeUp>
            )
          )}
        </div>
      </div>
    </header>
  )
}
