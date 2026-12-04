// Typed calls to the local adforge API. Types come from src/api/schema.d.ts (`npm run gen:api`).
import type { components } from './schema'

export type S = components['schemas']
export type Brief = S['Brief']
export type RunSummary = S['RunSummary']
export type RunDetail = S['RunDetail']
export type Variant = S['Variant']
export type QAReport = S['QAReport']
export type Rule = S['Rule']
export type Job = S['Job']
export type Meta = S['Meta']
export type ProposeOut = S['ProposeOut']
export type ApproveOut = S['ApproveOut']

export type FieldError = { loc: (string | number)[]; msg: string }

/** An API error: `status` + a readable message; `fields` for 422 validation errors. */
export class ApiError extends Error {
  status: number
  fields: FieldError[]
  constructor(status: number, message: string, fields: FieldError[] = []) {
    super(message)
    this.status = status
    this.fields = fields
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  if (res.ok) return (await res.json()) as T
  let detail: unknown = res.statusText
  try {
    detail = ((await res.json()) as { detail?: unknown }).detail ?? detail
  } catch {
    /* not JSON */
  }
  if (Array.isArray(detail)) {
    const fields = detail as FieldError[]
    throw new ApiError(res.status, fields.map((f) => `${f.loc.at(-1)}: ${f.msg}`).join('; '), fields)
  }
  throw new ApiError(res.status, String(detail))
}

const post = <T>(path: string, body: unknown) =>
  request<T>(path, { method: 'POST', body: JSON.stringify(body) })

export const api = {
  meta: () => request<Meta>('/api/meta'),
  runs: () => request<RunSummary[]>('/api/runs'),
  run: (name: string) => request<RunDetail>(`/api/runs/${encodeURIComponent(name)}`),
  approve: (run: string, index: number, note: string, force = false) =>
    post<ApproveOut>(`/api/runs/${encodeURIComponent(run)}/variants/${index}/approve`, { note, force }),
  reject: (run: string, index: number, note: string) =>
    post<{ status: string }>(`/api/runs/${encodeURIComponent(run)}/variants/${index}/reject`, { note }),
  rules: () => request<Rule[]>('/api/rules'),
  propose: (run: string, variant: number, note: string) =>
    post<ProposeOut>('/api/rules/propose', { run, variant, note }),
  saveRule: (rule: Rule) => post<Rule>('/api/rules', rule),
  ruleOff: (id: number) => post<{ status: string }>(`/api/rules/${id}/off`, {}),
  jobs: () => request<Job[]>('/api/jobs'),
  job: (id: string) => request<Job>(`/api/jobs/${id}`),
  startJob: (brief: Brief, variants?: number[]) =>
    post<Job>('/api/jobs', { brief, variants: variants?.length ? variants : null }),
}
