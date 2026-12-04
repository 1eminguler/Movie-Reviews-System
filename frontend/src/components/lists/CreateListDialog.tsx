import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { type FormEvent, useEffect, useRef, useState } from 'react'
import { getErrorMessage, getErrorStatus } from '../../api/errors.ts'
import { useCreateList } from '../../hooks/useLists.ts'
import { EASE_ENTER } from '../../lib/motion.ts'
import type { ListSummary, ListVisibility } from '../../types.ts'
import FormError from '../auth/FormError.tsx'

interface CreateListDialogProps {
  open: boolean
  onClose: () => void
  onCreated?: (list: ListSummary) => void | Promise<void>
  ownerUsername?: string
}

const NAME_MAX = 100
const DESC_MAX = 500

function CreateListForm({
  onClose,
  onCreated,
  ownerUsername,
}: Omit<CreateListDialogProps, 'open'>) {
  const createMutation = useCreateList(ownerUsername)

  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [visibility, setVisibility] = useState<ListVisibility>('private')
  const [nameError, setNameError] = useState<string | null>(null)
  const [formError, setFormError] = useState<string | null>(null)

  const nameInputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    const focusTimer = window.setTimeout(() => {
      nameInputRef.current?.focus()
    }, 20)
    return () => window.clearTimeout(focusTimer)
  }, [])

  const descLength = description.length
  const descTooLong = descLength > DESC_MAX

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setNameError(null)
    setFormError(null)

    const trimmedName = name.trim()
    if (!trimmedName) {
      setNameError('List name is required.')
      return
    }
    if (trimmedName.length > NAME_MAX) {
      setNameError(`List name must be ${NAME_MAX} characters or fewer.`)
      return
    }
    if (descTooLong) {
      return
    }

    try {
      const created = await createMutation.mutateAsync({
        name: trimmedName,
        description: description.trim() ? description.trim() : null,
        visibility,
      })
      await onCreated?.(created)
      onClose()
    } catch (err) {
      if (getErrorStatus(err) === 409) {
        setNameError('You already have a list with this name.')
      } else {
        setFormError(getErrorMessage(err))
      }
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="flex flex-1 flex-col gap-6">
      <FormError message={formError} />

      <div>
        <label
          htmlFor="new-list-name"
          className="mb-2 block text-[13px] font-medium text-mute"
        >
          Name
        </label>
        <input
          ref={nameInputRef}
          id="new-list-name"
          type="text"
          maxLength={NAME_MAX}
          required
          value={name}
          onChange={(e) => {
            setName(e.target.value)
            if (nameError) setNameError(null)
          }}
          aria-invalid={Boolean(nameError)}
          aria-describedby={nameError ? 'new-list-name-error' : undefined}
          placeholder="Weekend double features"
          className="field"
        />
        {nameError && (
          <p
            id="new-list-name-error"
            role="alert"
            className="mt-1.5 text-[13px] text-neg"
          >
            {nameError}
          </p>
        )}
      </div>

      <div>
        <div className="mb-2 flex items-baseline justify-between gap-2">
          <label
            htmlFor="new-list-description"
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
          id="new-list-description"
          rows={4}
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          placeholder="What brings these films together"
          className="field"
        />
      </div>

      <fieldset className="space-y-2.5">
        <legend className="text-[13px] font-medium text-mute">
          Visibility
        </legend>
        <div className="grid grid-cols-2 gap-3 pt-1">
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
                  name="new-list-visibility"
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

      <div className="mt-auto flex flex-wrap items-center gap-3 pt-4">
        <button
          type="submit"
          disabled={createMutation.isPending || descTooLong}
          className="btn btn-primary min-h-[44px] flex-1"
        >
          {createMutation.isPending ? 'Creating…' : 'Create list'}
        </button>
        <button
          type="button"
          onClick={onClose}
          className="btn btn-ghost min-h-[44px]"
        >
          Cancel
        </button>
      </div>
    </form>
  )
}

export default function CreateListDialog({
  open,
  onClose,
  onCreated,
  ownerUsername,
}: CreateListDialogProps) {
  const reduce = useReducedMotion()
  const previousFocusRef = useRef<HTMLElement | null>(null)

  useEffect(() => {
    if (!open) return undefined
    previousFocusRef.current = document.activeElement as HTMLElement | null

    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation()
        onClose()
      }
    }
    document.addEventListener('keydown', onKey)
    const prevOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'

    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = prevOverflow
      previousFocusRef.current?.focus?.()
    }
  }, [open, onClose])

  return (
    <AnimatePresence>
      {open && (
        <div
          className="fixed inset-0 z-50"
          role="dialog"
          aria-modal="true"
          aria-labelledby="create-list-title"
        >
          <motion.div
            className="absolute inset-0 bg-black/65 backdrop-blur-sm"
            initial={reduce ? false : { opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.2 }}
            onClick={onClose}
          />
          <motion.aside
            className="absolute inset-0 flex w-full flex-col overflow-y-auto bg-panel p-6 sm:inset-y-0 sm:left-auto sm:right-0 sm:w-[min(440px,100vw)] sm:border-l sm:border-line sm:p-8"
            initial={reduce ? false : { x: '100%' }}
            animate={{ x: 0 }}
            exit={reduce ? { opacity: 0 } : { x: '100%', transition: { duration: 0.2 } }}
            transition={{ duration: 0.3, ease: EASE_ENTER }}
          >
            <div className="mb-8 flex items-center justify-between gap-4">
              <h2
                id="create-list-title"
                className="font-display text-[34px] leading-none text-ink"
              >
                New <em>list</em>
              </h2>
              <button
                type="button"
                onClick={onClose}
                aria-label="Close new list dialog"
                className="btn btn-ghost h-11! w-11! px-0!"
              >
                <svg
                  viewBox="0 0 24 24"
                  className="h-5 w-5"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.75"
                  aria-hidden="true"
                >
                  <path strokeLinecap="round" d="M6 18 18 6M6 6l12 12" />
                </svg>
              </button>
            </div>

            <CreateListForm
              onClose={onClose}
              onCreated={onCreated}
              ownerUsername={ownerUsername}
            />
          </motion.aside>
        </div>
      )}
    </AnimatePresence>
  )
}
