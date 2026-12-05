import { type FormEvent, useState } from 'react'
import { getErrorMessage, getErrorStatus } from '../../api/errors.ts'
import { useUpdateList } from '../../hooks/useLists.ts'
import type { ListDetail, ListVisibility } from '../../types.ts'
import AuthField from '../auth/AuthField.tsx'
import FormError from '../auth/FormError.tsx'

interface ListEditPanelProps {
  list: ListDetail
  onDone: () => void
}

const NAME_MAX = 100
const DESC_MAX = 500

export default function ListEditPanel({ list, onDone }: ListEditPanelProps) {
  const isCustom = list.kind === 'custom'
  const updateMutation = useUpdateList(list.id, list.owner_username)

  const [name, setName] = useState(list.name)
  const [description, setDescription] = useState(list.description ?? '')
  const [visibility, setVisibility] = useState<ListVisibility>(list.visibility)
  const [nameError, setNameError] = useState<string | null>(null)
  const [formError, setFormError] = useState<string | null>(null)

  const descLength = description.length
  const descTooLong = descLength > DESC_MAX

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setNameError(null)
    setFormError(null)

    if (isCustom) {
      const trimmedName = name.trim()
      if (!trimmedName) {
        setNameError('List name is required.')
        return
      }
      if (trimmedName.length > NAME_MAX) {
        setNameError(`List name must be ${NAME_MAX} characters or fewer.`)
        return
      }
      if (descTooLong) return
    }

    try {
      await updateMutation.mutateAsync(
        isCustom
          ? {
              name: name.trim(),
              description: description.trim() ? description.trim() : null,
              visibility,
            }
          : { visibility },
      )
      onDone()
    } catch (err) {
      if (getErrorStatus(err) === 409) {
        setNameError('You already have a list with this name.')
      } else {
        setFormError(getErrorMessage(err))
      }
    }
  }

  return (
    <form
      onSubmit={handleSubmit}
      noValidate
      className="mt-6 max-w-[640px] space-y-5 rounded-2xl border border-line bg-panel p-6"
    >
      <FormError message={formError} />

      {isCustom && (
        <>
          <AuthField
            id="edit-list-name"
            label="Name"
            type="text"
            maxLength={NAME_MAX}
            required
            value={name}
            onChange={(e) => {
              setName(e.target.value)
              if (nameError) setNameError(null)
            }}
            error={nameError}
          />

          <div>
            <div className="mb-2 flex items-baseline justify-between gap-2">
              <label
                htmlFor="edit-list-description"
                className="text-[13px] font-medium text-mute"
              >
                Description (optional)
              </label>
              <span
                aria-live="polite"
                className={`text-[13px] tabular-nums ${
                  descTooLong ? 'text-neg' : 'text-mute'
                }`}
              >
                {descLength} / {DESC_MAX}
              </span>
            </div>
            <textarea
              id="edit-list-description"
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="field"
            />
          </div>
        </>
      )}

      <fieldset className="space-y-2.5">
        <legend className="text-[13px] font-medium text-mute">
          Visibility
        </legend>
        <div className="grid max-w-[360px] grid-cols-2 gap-3 pt-1">
          {(['private', 'public'] as const).map((option) => {
            const checked = visibility === option
            return (
              <label
                key={option}
                className={`flex min-h-[44px] cursor-pointer items-center gap-3 rounded-xl border px-4 py-2.5 text-[14px] transition-colors ${
                  checked
                    ? 'border-ink bg-raised text-ink'
                    : 'border-line bg-night/40 text-mute hover:text-ink'
                }`}
              >
                <input
                  type="radio"
                  name="edit-list-visibility"
                  value={option}
                  checked={checked}
                  onChange={() => setVisibility(option)}
                  className="accent-[var(--color-accent)]"
                />
                <span>{option === 'private' ? 'Private' : 'Public'}</span>
              </label>
            )
          })}
        </div>
      </fieldset>

      <div className="flex flex-wrap items-center gap-3 pt-1">
        <button
          type="submit"
          disabled={updateMutation.isPending || (isCustom && descTooLong)}
          className="btn btn-primary min-h-[44px]"
        >
          {updateMutation.isPending ? 'Saving…' : 'Save changes'}
        </button>
        <button
          type="button"
          onClick={onDone}
          className="btn btn-ghost min-h-[44px]"
        >
          Cancel
        </button>
      </div>
    </form>
  )
}
