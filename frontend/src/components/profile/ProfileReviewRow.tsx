import { type FormEvent, useState } from 'react'
import { Link } from 'react-router-dom'
import { getErrorMessage } from '../../api/errors.ts'
import { useDeleteMyReview, useUpdateMyReview } from '../../hooks/useReviews.ts'
import { toPlainText } from '../../lib/format.ts'
import type { ReviewWithMovie } from '../../types.ts'
import Poster from '../ui/Poster.tsx'
import RatingStars from '../ui/RatingStars.tsx'
import SentimentBadge from '../ui/SentimentBadge.tsx'

function formatDate(iso: string): string {
  try {
    return new Intl.DateTimeFormat('en-US', {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
    }).format(new Date(iso))
  } catch {
    return iso
  }
}

interface ProfileReviewRowProps {
  review: ReviewWithMovie
  isOwner: boolean
}

export default function ProfileReviewRow({
  review,
  isOwner,
}: ProfileReviewRowProps) {
  const updateMutation = useUpdateMyReview(review.movie_id)
  const deleteMutation = useDeleteMyReview(review.movie_id)

  const [isEditing, setIsEditing] = useState(false)
  const [editRating, setEditRating] = useState<number>(review.rating)
  const [editText, setEditText] = useState<string>(review.review_text ?? '')
  const [actionError, setActionError] = useState<string | null>(null)
  const [expanded, setExpanded] = useState(false)

  // Uzun yorumlar beş satırda kesilir; tamamı isteğe bağlı açılır
  const plainText = review.review_text ? toPlainText(review.review_text) : ''
  const isLong = plainText.length > 360

  const handleSave = async (e: FormEvent) => {
    e.preventDefault()
    setActionError(null)
    if (editRating < 1 || editRating > 5) {
      setActionError('Please select a rating between 1 and 5.')
      return
    }
    try {
      const cleanText = editText.trim() ? editText.trim() : null
      await updateMutation.mutateAsync({
        rating: editRating,
        review_text: cleanText,
      })
      setIsEditing(false)
    } catch (err) {
      setActionError(getErrorMessage(err))
    }
  }

  const handleDelete = async () => {
    setActionError(null)
    try {
      await deleteMutation.mutateAsync()
    } catch (err) {
      setActionError(getErrorMessage(err))
    }
  }

  return (
    <article
      className={`grid grid-cols-[72px_minmax(0,1fr)] items-start gap-6 border-b border-line py-6 ${
        isOwner ? 'sm:grid-cols-[72px_minmax(0,1fr)_auto]' : ''
      }`}
    >
      <Link
        to={`/movies/${review.movie_id}`}
        viewTransition
        className="block w-[72px] shrink-0 overflow-hidden rounded-xl"
      >
        <Poster
          path={review.movie_poster_path}
          title={review.movie_title}
          size="sm"
          className="rounded-xl"
        />
      </Link>

      <div className="min-w-0 space-y-2.5">
        <Link
          to={`/movies/${review.movie_id}`}
          viewTransition
          className="font-display inline-block text-[26px] leading-tight text-ink hover:underline"
        >
          {review.movie_title}
        </Link>

        <div className="flex flex-wrap items-center gap-3">
          <RatingStars value={review.rating} size="sm" />
          <SentimentBadge
            status={review.sentiment_status}
            label={review.sentiment_label}
            score={review.sentiment_score}
          />
          <time className="text-[13px] text-mute">
            {formatDate(review.created_at)}
          </time>
        </div>

        {isOwner && isEditing ? (
          <form onSubmit={handleSave} className="mt-3 max-w-[70ch] space-y-4">
            <div>
              <span className="mb-2 block text-[13px] font-medium text-mute">
                Your rating
              </span>
              <RatingStars
                value={editRating}
                onChange={(val) => setEditRating(val)}
                size="md"
              />
            </div>

            <div>
              <label
                htmlFor={`edit-review-text-${review.id}`}
                className="mb-2 block text-[13px] font-medium text-mute"
              >
                Your review (optional)
              </label>
              <textarea
                id={`edit-review-text-${review.id}`}
                rows={3}
                value={editText}
                onChange={(e) => setEditText(e.target.value)}
                className="field"
                placeholder="Share your thoughts on the film…"
              />
            </div>

            {actionError && (
              <p role="alert" className="text-[13px] text-neg">
                {actionError}
              </p>
            )}

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="submit"
                disabled={updateMutation.isPending}
                className="btn btn-primary btn-sm min-h-[44px]"
              >
                {updateMutation.isPending ? 'Saving…' : 'Save changes'}
              </button>
              <button
                type="button"
                onClick={() => {
                  setIsEditing(false)
                  setActionError(null)
                }}
                className="btn btn-ghost btn-sm min-h-[44px]"
              >
                Cancel
              </button>
            </div>
          </form>
        ) : (
          <>
            {plainText && (
              <div>
                <p
                  id={`profile-review-text-${review.id}`}
                  className={`max-w-[70ch] whitespace-pre-line text-[16px] leading-relaxed text-ink ${
                    isLong && !expanded ? 'line-clamp-5' : ''
                  }`}
                >
                  {plainText}
                </p>
                {isLong && (
                  <button
                    type="button"
                    onClick={() => setExpanded((v) => !v)}
                    aria-expanded={expanded}
                    aria-controls={`profile-review-text-${review.id}`}
                    className="mt-1 inline-flex min-h-[44px] cursor-pointer items-center text-[14px] font-medium text-mute underline-offset-4 hover:text-ink hover:underline"
                  >
                    {expanded ? 'Show less' : 'Read more'}
                  </button>
                )}
              </div>
            )}

            {actionError && (
              <p role="alert" className="text-[13px] text-neg">
                {actionError}
              </p>
            )}
          </>
        )}
      </div>

      {isOwner && (
        <div className="col-span-2 flex items-center gap-2 sm:col-span-1 sm:self-start">
          <button
            type="button"
            onClick={() => {
              setEditRating(review.rating)
              setEditText(review.review_text ?? '')
              setActionError(null)
              setIsEditing((prev) => !prev)
            }}
            className="btn btn-ghost btn-sm min-h-[44px]"
          >
            {isEditing ? 'Cancel' : 'Edit'}
          </button>
          <button
            type="button"
            onClick={handleDelete}
            disabled={deleteMutation.isPending}
            className="btn btn-ghost btn-sm min-h-[44px] hover:text-neg"
          >
            {deleteMutation.isPending ? 'Deleting…' : 'Delete'}
          </button>
        </div>
      )}
    </article>
  )
}
