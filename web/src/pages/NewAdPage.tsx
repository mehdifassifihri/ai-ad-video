import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { api } from '../api/client'
import { BriefForm } from '../components/BriefForm'

export function NewAdPage() {
  const navigate = useNavigate()
  const meta = useQuery({ queryKey: ['meta'], queryFn: api.meta })
  const p = meta.data?.providers
  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">New ad</h1>
        <p className="text-sm text-zinc-400">
          Write a brief. adforge plans the script and 5 hooks, voices them, edits, renders and checks 5 ads.
        </p>
      </div>
      {p && (!p.llm_ready || !p.voice_ready) && (
        <p className="rounded-lg bg-amber-950 p-3 text-sm text-amber-200">
          {!p.llm_ready && `The ${p.llm} key is missing in .env. `}
          {!p.voice_ready && `The ${p.voice} voice is not set up in .env. `}
          Runs will fail until it is added.
        </p>
      )}
      <BriefForm
        meta={meta.data}
        onSubmit={async (brief, quick) => {
          const job = await api.startJob(brief, quick ? [1] : undefined)
          navigate(`/jobs/${job.id}`)
        }}
      />
    </div>
  )
}
