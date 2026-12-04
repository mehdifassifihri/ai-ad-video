import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import { useToast } from '../lib/toast'

export function RulesPage() {
  const queryClient = useQueryClient()
  const toast = useToast()
  const rules = useQuery({ queryKey: ['rules'], queryFn: api.rules })
  const off = useMutation({
    mutationFn: api.ruleOff,
    onSuccess: (_, id) => {
      toast(`Rule #${id} switched off`)
      queryClient.invalidateQueries({ queryKey: ['rules'] })
    },
  })
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Rules</h1>
        <p className="text-sm text-zinc-400">Learned from your notes. Active rules apply to every matching new run.</p>
      </div>
      {rules.data?.length === 0 && <p className="text-zinc-400">No rules yet. Write a note under an ad and press “Note → rule”.</p>}
      <ul className="space-y-2">
        {rules.data?.map((rule) => (
          <li key={rule.id} className={`card flex items-start gap-4 p-4 ${rule.active ? '' : 'opacity-50'}`}>
            <span className="font-mono text-sm text-zinc-500">#{rule.id}</span>
            <div className="min-w-0 flex-1 space-y-1">
              <p>{rule.rule_text}</p>
              <p className="text-xs text-zinc-500">
                {rule.scope === 'global' ? 'all ads' : `${rule.scope}: ${rule.scope_value}`} · {(rule.applies_to ?? []).join(', ')}
                {Object.entries(rule.style_changes ?? {}).map(([k, v]) => (
                  <span key={k} className="ml-2 rounded bg-zinc-800 px-1.5 py-0.5 font-mono text-zinc-300">{k} = {String(v)}</span>
                ))}
              </p>
            </div>
            {rule.active ? (
              <button className="btn-ghost" disabled={off.isPending} onClick={() => off.mutate(rule.id!)}>Turn off</button>
            ) : (
              <span className="text-xs text-zinc-500">off</span>
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}
