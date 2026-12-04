import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router'
import { api } from '../api/client'
import { QABadge } from '../components/QA'
import { VariantCard } from '../components/VariantCard'

export function RunPage() {
  const { name = '' } = useParams()
  const { data: run, error, isLoading } = useQuery({ queryKey: ['run', name], queryFn: () => api.run(name) })
  if (isLoading) return <p className="text-zinc-400">Loading…</p>
  if (error || !run) return <p className="text-red-400">{error?.message ?? 'Run not found'}</p>
  return (
    <div className="space-y-6">
      <Link to="/" className="text-sm text-zinc-400 hover:text-zinc-200">← All runs</Link>
      <header className="card space-y-3 p-5">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-semibold">{run.brief.product}</h1>
          <QABadge status={run.qa_status} />
          <span className="text-sm text-zinc-500">{run.created ? new Date(run.created).toLocaleString() : run.name}</span>
        </div>
        <p className="text-sm text-zinc-300"><span className="text-zinc-500">Angle:</span> {run.brief.angle}</p>
        <p className="text-sm text-zinc-300">
          <span className="text-zinc-500">CTA:</span> {run.brief.cta} · <span className="text-zinc-500">Format:</span> {run.brief.format}
        </p>
        {run.rules_applied.length > 0 && (
          <details className="text-sm">
            <summary className="cursor-pointer text-zinc-400">{run.rules_applied.length} rule(s) applied to this run</summary>
            <ul className="mt-2 list-disc pl-5 text-zinc-300">
              {run.rules_applied.map((r) => <li key={r.id}>#{r.id} {r.rule_text}</li>)}
            </ul>
          </details>
        )}
      </header>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-5">
        {run.variants.map((v) => <VariantCard key={v.index} run={run.name} variant={v} />)}
      </div>
    </div>
  )
}
