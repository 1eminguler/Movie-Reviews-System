import { useState } from 'react'
import { avatarSrc, getUserInitials } from '../../lib/avatar.ts'

interface AvatarProps {
  url?: string | null
  name: string
  sizeClass?: string
  textClass?: string
  decorative?: boolean
  className?: string
}

export default function Avatar({
  url,
  name,
  sizeClass = 'h-12 w-12',
  textClass = 'text-[18px]',
  decorative = false,
  className = '',
}: AvatarProps) {
  const src = avatarSrc(url)
  const [failedSrc, setFailedSrc] = useState<string | null>(null)
  const showImage = Boolean(src && failedSrc !== src)

  return (
    <span
      className={`relative inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full bg-raised text-ink select-none ${sizeClass} ${className}`}
    >
      {showImage && src ? (
        <img
          src={src}
          alt={decorative ? '' : `${name}'s profile photo`}
          onError={() => setFailedSrc(src)}
          className="h-full w-full object-cover"
        />
      ) : (
        <span
          aria-hidden={decorative ? 'true' : undefined}
          className={`font-display leading-none text-ink ${textClass}`}
        >
          {getUserInitials(name)}
        </span>
      )}
    </span>
  )
}
