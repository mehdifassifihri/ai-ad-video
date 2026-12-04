import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { api } from '../api/client'
import { jobPercent } from '../lib/progress'

export function JobProgress({ jobId }: { jobId: string }) {
  const { data: job, error } = useQuery({
    queryKey: ['job', jobId],
    queryFn: () => api.job(jobId),
    refetchInterval: (q) => (['done', 'failed'].includes(q.state.data?.status ?? '') ? false : 1500),
  })
  if (error) return <p className="text-red-400">{error.message}</p>
  if (!job) return <p className="text-zinc-400">Loading…</p>
  const pct = jobPercent(job)
  return (
    <section className="card space-y-4 p-6" aria-label="Run progress">
      <div className="flex items-center justify-between">
        <h2 className="font-semibold">{job.name}</h2>
        <span className="text-sm text-zinc-400">{job.status}</span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-zinc-800">
        <div className={`h-full transition-all ${job.status === 'failed' ? 'bg-red-500' : 'bg-brand-400'}`}
          style={{ width: `${pct}%` }} role="progressbar" aria-valuenow={pct} />
      </div>
      <ol className="space-y-1 text-sm">
        {(job.stages ?? []).map((s, i, all) => (
          <li key={i} className={i === all.length - 1 && job.status === 'running' ? 'text-zinc-100' : 'text-zinc-500'}>
            {i === all.length - 1 && job.status === 'running' ? '● ' : '✓ '}{s}
          </li>
        ))}
        {job.status === 'queued' && <li className="text-zinc-400">waiting for the previous run to finish…</li>}
      </ol>
      {job.status === 'failed' && <p className="rounded-lg bg-red-950 p-3 text-sm text-red-300">{job.error}</p>}
      {job.status === 'done' && job.run && (
        <Link className="btn-primary" to={`/runs/${job.run}`}>Review the ads →</Link>
      )}
    </section>
  )
}
