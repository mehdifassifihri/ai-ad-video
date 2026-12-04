import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api, ApiError, type ProposeOut, type Variant } from '../api/client'
import { QABadge, QAChecks } from './QA'
import { RuleDialog } from './RuleDialog'
import { useToast } from '../lib/toast'

export function VariantCard({ run, variant }: { run: string; variant: Variant }) {
  const [note, setNote] = useState('')
  const [needsForce, setNeedsForce] = useState(false)
  const [proposal, setProposal] = useState<ProposeOut | null>(null)
  const toast = useToast()
  const queryClient = useQueryClient()
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ['run', run] })
    queryClient.invalidateQueries({ queryKey: ['runs'] })
  }

  const approve = useMutation({
    mutationFn: (force: boolean) => api.approve(run, variant.index, note, force),
    onSuccess: (out) => {
      setNeedsForce(false)
      toast(`Approved → exports/${out.export}`)
      refresh()
    },
    onError: (err) => {
      if (err instanceof ApiError && err.status === 409) setNeedsForce(true)
      else toast(err.message, 'error')
    },
  })
  const reject = useMutation({
    mutationFn: () => api.reject(run, variant.index, note),
    onSuccess: () => {
      toast(`Hook ${variant.index} rejected`)
      refresh()
    },
    onError: (err) => toast(err.message, 'error'),
  })
  const propose = useMutation({
    mutationFn: () => api.propose(run, variant.index, note),
    onSuccess: setProposal,
    onError: (err) => toast(err.message, 'error'),
  })

  return (
    <article className="card flex flex-col overflow-hidden" aria-label={`Hook ${variant.index}`}>
      <div className="aspect-[9/16] bg-black">
        {variant.video_url ? (
          <video className="h-full w-full object-contain" src={variant.video_url}
            poster={variant.poster_url ?? undefined} controls preload="metadata" />
        ) : (
          <div className="flex h-full items-center justify-center text-sm text-zinc-500">not rendered</div>
        )}
      </div>
      <div className="flex flex-1 flex-col gap-3 p-4">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-semibold">Hook {variant.index}</span>
          <span className="rounded-full bg-zinc-800 px-2 py-0.5 text-xs text-zinc-300">
            {variant.angle.replace(/_/g, ' ')}
          </span>
          {variant.duration != null && <span className="text-xs text-zinc-500">{variant.duration.toFixed(1)} s</span>}
          {variant.decision && (
            <span className={`ml-auto text-xs font-medium ${variant.decision === 'approved' ? 'text-emerald-400' : 'text-red-400'}`}>
              {variant.decision}
            </span>
          )}
        </div>
        <p className="text-sm text-zinc-200">“{variant.hook}”</p>
        {variant.qa ? (
          <div className="space-y-2">
            <QABadge status={variant.qa.status} />
            <QAChecks report={variant.qa} />
          </div>
        ) : (
          <p className="text-xs text-zinc-500">QA: not checked</p>
        )}
        {variant.video_url && (
          <div className="mt-auto space-y-2">
            <textarea className="field" rows={2} placeholder="Note, e.g. captions too small"
              aria-label={`Note for hook ${variant.index}`}
              value={note} onChange={(e) => setNote(e.target.value)} />
            {needsForce && (
              <p className="text-xs text-amber-300">QA says this ad needs attention. Approve anyway?</p>
            )}
            <div className="flex flex-wrap gap-2">
              <button className="btn-primary" disabled={approve.isPending}
                onClick={() => approve.mutate(needsForce)}>
                {needsForce ? 'Approve anyway' : 'Approve'}
              </button>
              <button className="btn-danger" disabled={reject.isPending} onClick={() => reject.mutate()}>
                Reject
              </button>
              <button className="btn-ghost ml-auto" disabled={!note.trim() || propose.isPending}
                onClick={() => propose.mutate()}>
                {propose.isPending ? 'Thinking…' : 'Note → rule'}
              </button>
            </div>
          </div>
        )}
      </div>
      {proposal && <RuleDialog proposal={proposal} onClose={() => setProposal(null)} />}
    </article>
  )
}
