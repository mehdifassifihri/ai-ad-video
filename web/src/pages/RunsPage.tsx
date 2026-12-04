import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { api } from '../api/client'
import { jobPercent } from '../lib/progress'
import { QABadge } from '../components/QA'

export function RunsPage() {
  const runs = useQuery({ queryKey: ['runs'], queryFn: api.runs })
  const jobs = useQuery({
    queryKey: ['jobs'],
    queryFn: api.jobs,
    refetchInterval: (q) => (q.state.data?.some((j) => j.status === 'running' || j.status === 'queued') ? 2000 : false),
  })
  const active = (jobs.data ?? []).filter((j) => j.status === 'running' || j.status === 'queued')
  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold">Runs</h1>
        <Link to="/new" className="btn-primary">+ New ad</Link>
      </div>
      {active.map((job) => (
        <Link key={job.id} to={`/jobs/${job.id}`} className="card block p-4 hover:border-brand-400/50">
          <div className="flex justify-between text-sm">
            <span className="font-medium">{job.name}</span>
            <span className="text-zinc-400">{job.stage || job.status}</span>
          </div>
          <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-zinc-800">
            <div className="h-full bg-brand-400" style={{ width: `${jobPercent(job)}%` }} />
          </div>
        </Link>
      ))}
      {runs.isLoading && <p className="text-zinc-400">Loading…</p>}
      {runs.error && <p className="text-red-400">Can't reach the adforge API: is `adforge serve` running?</p>}
      {runs.data?.length === 0 && (
        <p className="text-zinc-400">No runs yet. <Link to="/new" className="text-brand-400">Make your first ad</Link>.</p>
      )}
      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {runs.data?.map((run) => (
          <li key={run.name}>
            <Link to={`/runs/${run.name}`} className="card block space-y-2 p-4 hover:border-brand-400/50">
              <div className="flex items-start justify-between gap-2">
                <span className="font-medium">{run.product}</span>
                <QABadge status={run.qa_status} />
              </div>
              <p className="text-xs text-zinc-500">
                {run.created ? new Date(run.created).toLocaleString() : run.name} · {run.format}
              </p>
              <p className="text-sm text-zinc-400">
                {run.rendered} ads · <span className={run.approved ? 'text-emerald-400' : ''}>{run.approved} approved</span>
              </p>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  )
}
