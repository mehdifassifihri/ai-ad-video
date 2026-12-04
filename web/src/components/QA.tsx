import { useState } from 'react'
import type { QAReport } from '../api/client'

const STATUS: Record<string, { label: string; className: string }> = {
  passed: { label: 'QA passed', className: 'bg-emerald-500/15 text-emerald-300 ring-emerald-500/30' },
  fixed: { label: 'QA fixed', className: 'bg-sky-500/15 text-sky-300 ring-sky-500/30' },
  needs_attention: { label: 'Needs attention', className: 'bg-amber-500/15 text-amber-300 ring-amber-500/30' },
}

export function QABadge({ status }: { status: string }) {
  const s = STATUS[status] ?? { label: status, className: 'bg-zinc-800 text-zinc-400 ring-zinc-700' }
  return (
    <span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ring-1 ${s.className}`}>
      {s.label}
    </span>
  )
}

export function QAChecks({ report }: { report: QAReport }) {
  const items = report.items ?? []
  const failed = items.filter((i) => !i.passed)
  const [open, setOpen] = useState(failed.length > 0)
  return (
    <div className="text-xs">
      <button className="text-zinc-400 hover:text-zinc-200" onClick={() => setOpen(!open)}>
        {open ? '▾' : '▸'} {items.length} checks
        {failed.length > 0 && <span className="text-red-400"> · {failed.length} failed</span>}
      </button>
      {(report.fixes ?? []).map((f) => (
        <p key={f} className="mt-1 text-sky-300">auto-fix: {f}</p>
      ))}
      {open && (
        <ul className="mt-2 space-y-1">
          {items.map((item) => (
            <li key={item.check} className="flex gap-2">
              <span className={item.skipped ? 'text-zinc-500' : item.passed ? 'text-emerald-400' : 'text-red-400'}>
                {item.skipped ? '–' : item.passed ? '✓' : '✗'}
              </span>
              <span className="min-w-0">
                <span className="font-medium text-zinc-300">{item.check.replace(/_/g, ' ')}</span>{' '}
                <span className={item.passed ? 'text-zinc-500' : 'text-red-300'}>{item.detail}</span>
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
