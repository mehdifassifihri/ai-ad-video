import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api, type ProposeOut, type Rule } from '../api/client'
import { useToast } from '../lib/toast'

const SCOPES = ['format', 'brand', 'global'] as const

/** Shows the LLM's proposed rule; nothing is saved until "Save rule". */
export function RuleDialog({ proposal, onClose }: { proposal: ProposeOut; onClose: () => void }) {
  const [rule, setRule] = useState<Rule>(proposal.rule)
  const toast = useToast()
  const queryClient = useQueryClient()
  const save = useMutation({
    mutationFn: () => api.saveRule(rule),
    onSuccess: (saved) => {
      toast(`Saved rule #${saved.id}: the next matching run will use it`)
      queryClient.invalidateQueries({ queryKey: ['rules'] })
      onClose()
    },
  })
  const changes = Object.entries(rule.style_changes ?? {})
  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/70 p-4" role="dialog" aria-label="Proposed rule">
      <div className="card w-full max-w-lg space-y-4 p-6">
        <div>
          <h2 className="text-lg font-semibold">Proposed rule</h2>
          <p className="text-sm text-zinc-400">Check it, edit it if needed, then save. Nothing is saved yet.</p>
        </div>
        <label className="block">
          <span className="label">Rule</span>
          <textarea className="field" rows={2} value={rule.rule_text}
            onChange={(e) => setRule({ ...rule, rule_text: e.target.value })} />
        </label>
        <div className="grid grid-cols-2 gap-3">
          <label className="block">
            <span className="label">Scope</span>
            <select className="field" value={rule.scope}
              onChange={(e) => setRule({ ...rule, scope: e.target.value as Rule['scope'] })}>
              {SCOPES.map((s) => <option key={s}>{s}</option>)}
            </select>
          </label>
          <label className="block">
            <span className="label">Scope value</span>
            <input className="field" value={rule.scope === 'global' ? '' : rule.scope_value ?? ''}
              disabled={rule.scope === 'global'}
              onChange={(e) => setRule({ ...rule, scope_value: e.target.value })} />
          </label>
        </div>
        <p className="text-sm text-zinc-400">
          Applies to: <span className="text-zinc-200">{(rule.applies_to ?? []).join(', ')}</span>
        </p>
        {changes.length > 0 && (
          <ul className="space-y-1 rounded-lg bg-zinc-950 p-3 font-mono text-sm">
            {changes.map(([field, value]) => (
              <li key={field}>
                {field}: <span className="text-zinc-400">{String(proposal.before[field])}</span> →{' '}
                <span className="font-semibold text-brand-400">{String(value)}</span>
              </li>
            ))}
          </ul>
        )}
        {save.error && <p className="text-sm text-red-400">{save.error.message}</p>}
        <div className="flex justify-end gap-2">
          <button className="btn-ghost" onClick={onClose}>Discard</button>
          <button className="btn-primary" disabled={save.isPending || !rule.rule_text.trim()}
            onClick={() => save.mutate()}>
            {save.isPending ? 'Saving…' : 'Save rule'}
          </button>
        </div>
      </div>
    </div>
  )
}
