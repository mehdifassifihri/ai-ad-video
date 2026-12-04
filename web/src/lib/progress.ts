import type { Job } from '../api/client'

const FIXED_STAGES = 5 // plan, voice, clips + music, edit, variants

/** Rough completion: the fixed stages, then a render + a QA step per hook. */
export function jobPercent(job: Job): number {
  if (job.status === 'done') return 100
  const stages = job.stages ?? []
  const last = [...stages].reverse().find((s) => /\(\d+\/\d+\)/.test(s))
  const hooks = last ? Number(/\/(\d+)\)/.exec(last)![1]) : 5
  const total = FIXED_STAGES + 2 * hooks + 1
  return Math.min(99, Math.round((stages.length / total) * 100))
}
