import { type ChangeEvent, type FormEvent, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { getErrorMessage, getErrorStatus, getValidationField } from '../api/errors.ts'
import { useAuth } from '../auth/useAuth.ts'
import AuthField from '../components/auth/AuthField.tsx'
import FormError from '../components/auth/FormError.tsx'
import { FadeUp, RiseWords } from '../components/motion/Reveal.tsx'
import Avatar from '../components/profile/Avatar.tsx'
import {
  useDeleteAvatar,
  useUpdateProfile,
  useUploadAvatar,
} from '../hooks/useProfiles.ts'
import { prepareAvatarImage, validateAvatarFile } from '../lib/avatar.ts'

const DISPLAY_NAME_MAX = 50
const USERNAME_MIN = 3
const USERNAME_MAX = 50
const USERNAME_PATTERN = /^[A-Za-z0-9_.]+$/
const BIO_MAX = 500

export default function EditProfilePage() {
  const { user } = useAuth()
  const navigate = useNavigate()

  const updateMutation = useUpdateProfile()
  const uploadAvatarMutation = useUploadAvatar()
  const deleteAvatarMutation = useDeleteAvatar()

  const fileInputRef = useRef<HTMLInputElement>(null)

  const [displayName, setDisplayName] = useState(user?.display_name ?? '')
  const [username, setUsername] = useState(user?.username ?? '')
  const [bio, setBio] = useState(user?.bio ?? '')
  const [avatarPreview, setAvatarPreview] = useState<string | null>(null)
  const [avatarRemoved, setAvatarRemoved] = useState(false)

  const [avatarError, setAvatarError] = useState<string | null>(null)
  const [displayNameError, setDisplayNameError] = useState<string | null>(null)
  const [usernameError, setUsernameError] = useState<string | null>(null)
  const [formError, setFormError] = useState<string | null>(null)

  const effectiveAvatarUrl = avatarRemoved
    ? null
    : (avatarPreview ?? user?.avatar_url ?? null)
  const hasAvatar = Boolean(effectiveAvatarUrl)
  const bioLength = bio.length
  const bioTooLong = bioLength > BIO_MAX

  const handleFileChange = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return

    setAvatarError(null)
    const validationError = validateAvatarFile(file)
    if (validationError) {
      setAvatarError(validationError)
      return
    }

    try {
      const prepared = await prepareAvatarImage(file)
      setAvatarRemoved(false)
      setAvatarPreview(prepared.previewUrl)
      await uploadAvatarMutation.mutateAsync({
        file: prepared.blob,
        filename: prepared.filename,
      })
    } catch (err) {
      setAvatarPreview(null)
      setAvatarError(
        err instanceof Error && !('isAxiosError' in err)
          ? err.message
          : getErrorMessage(err),
      )
    }
  }

  const handleRemoveAvatar = async () => {
    setAvatarError(null)
    try {
      await deleteAvatarMutation.mutateAsync()
      setAvatarPreview(null)
      setAvatarRemoved(true)
    } catch (err) {
      setAvatarError(getErrorMessage(err))
    }
  }

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setDisplayNameError(null)
    setUsernameError(null)
    setFormError(null)

    const trimmedDisplay = displayName.trim()
    const trimmedUsername = username.trim()

    if (trimmedDisplay.length > DISPLAY_NAME_MAX) {
      setDisplayNameError(
        `Display name must be ${DISPLAY_NAME_MAX} characters or fewer.`,
      )
      return
    }

    if (
      trimmedUsername.length < USERNAME_MIN ||
      trimmedUsername.length > USERNAME_MAX
    ) {
      setUsernameError(
        `Username must be between ${USERNAME_MIN} and ${USERNAME_MAX} characters.`,
      )
      return
    }

    // Desen yalnızca yeni seçilen kullanıcı adına uygulanır; backend'de desen yok ve
    // kayıtta boşluklu adlar da açılabildiği için mevcut ad profil kaydını engellememeli
    if (trimmedUsername !== user?.username && !USERNAME_PATTERN.test(trimmedUsername)) {
      setUsernameError(
        'Username can only contain letters, digits, underscores, and dots.',
      )
      return
    }

    if (bioTooLong) return

    try {
      const updated = await updateMutation.mutateAsync({
        username: trimmedUsername,
        display_name: trimmedDisplay || null,
        bio: bio.trim() || null,
      })
      navigate(`/u/${encodeURIComponent(updated.username)}`)
    } catch (err) {
      const message = getErrorMessage(err)
      const field = getValidationField(err)
      if (getErrorStatus(err) === 409 || field === 'username') {
        setUsernameError(message)
      } else if (field === 'display_name') {
        setDisplayNameError(message)
      } else {
        setFormError(message)
      }
    }
  }

  const avatarBusy =
    uploadAvatarMutation.isPending || deleteAvatarMutation.isPending

  return (
    <div className="page-gutter pb-16 pt-10 md:pt-16">
      <div className="max-w-[640px]">
        <h1 className="font-display text-[clamp(44px,6vw,76px)] leading-[0.95] text-ink">
          <RiseWords text="Edit" />{' '}
          <em>
            <RiseWords text="profile" delay={0.06} />
          </em>
        </h1>

        <FadeUp delay={0.14}>
          <section
            aria-label="Profile photo"
            className="mt-10 border-b border-line pb-8"
          >
            <div className="flex flex-wrap items-center gap-6">
              <Avatar
                url={effectiveAvatarUrl}
                name={displayName.trim() || username.trim() || 'Profile'}
                sizeClass="h-24 w-24"
                textClass="text-[32px]"
              />

              <div className="space-y-3">
                <div className="flex flex-wrap items-center gap-3">
                  <div className="relative">
                    <input
                      ref={fileInputRef}
                      id="avatar-upload-input"
                      type="file"
                      accept="image/jpeg,image/png,image/webp"
                      onChange={handleFileChange}
                      disabled={avatarBusy}
                      className="peer sr-only"
                    />
                    <label
                      htmlFor="avatar-upload-input"
                      className="btn btn-ghost btn-sm min-h-[44px] cursor-pointer peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-ink"
                    >
                      {uploadAvatarMutation.isPending
                        ? 'Uploading…'
                        : 'Upload photo'}
                    </label>
                  </div>

                  {hasAvatar && (
                    <button
                      type="button"
                      onClick={handleRemoveAvatar}
                      disabled={avatarBusy}
                      className="btn btn-ghost btn-sm min-h-[44px] hover:text-neg"
                    >
                      {deleteAvatarMutation.isPending
                        ? 'Removing…'
                        : 'Remove photo'}
                    </button>
                  )}
                </div>

                <p className="text-[13px] text-mute">
                  JPEG, PNG, or WebP up to 10 MB. Cropped to 256×256.
                </p>
              </div>
            </div>

            {avatarError && (
              <p role="alert" className="mt-3 text-[13px] text-neg">
                {avatarError}
              </p>
            )}
          </section>
        </FadeUp>

        <form onSubmit={handleSubmit} noValidate className="mt-8 space-y-6">
          <FormError message={formError} />

          <AuthField
            id="profile-display-name"
            label="Display name"
            type="text"
            maxLength={DISPLAY_NAME_MAX}
            value={displayName}
            onChange={(e) => {
              setDisplayName(e.target.value)
              if (displayNameError) setDisplayNameError(null)
            }}
            placeholder="Your name"
            error={displayNameError}
          />

          <AuthField
            id="profile-username"
            label="Username"
            type="text"
            required
            minLength={USERNAME_MIN}
            maxLength={USERNAME_MAX}
            value={username}
            onChange={(e) => {
              setUsername(e.target.value)
              if (usernameError) setUsernameError(null)
            }}
            error={usernameError}
          />

          <div>
            <div className="mb-2 flex items-baseline justify-between gap-2">
              <label
                htmlFor="profile-bio"
                className="text-[13px] font-medium text-mute"
              >
                About
              </label>
              <span
                aria-live="polite"
                className={`text-[13px] tabular-nums ${
                  bioTooLong ? 'text-neg' : 'text-mute'
                }`}
              >
                {bioLength} / {BIO_MAX}
              </span>
            </div>
            <textarea
              id="profile-bio"
              rows={4}
              value={bio}
              onChange={(e) => setBio(e.target.value)}
              placeholder="A short line about what you watch"
              className="field"
            />
          </div>

          <div className="flex flex-wrap items-center gap-3 pt-2">
            <button
              type="submit"
              disabled={updateMutation.isPending || bioTooLong}
              className="btn btn-primary min-h-[44px]"
            >
              {updateMutation.isPending ? 'Saving…' : 'Save changes'}
            </button>
            <Link to="/profile" className="btn btn-ghost min-h-[44px]">
              Cancel
            </Link>
          </div>
        </form>
      </div>
    </div>
  )
}
