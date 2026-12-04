import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { Job } from '../api/client'
import { jobPercent } from '../lib/progress'
import { mockApi, renderWithApp } from '../test/utils'
import { JobProgress } from './JobProgress'

const job = (over: Partial<Job>): Job => ({
  id: 'j1', name: 'stride-one', status: 'running', stage: '', stages: [], run: null, error: null,
  created: '2026-12-04T03:00:00', ...over,
})

describe('job progress', () => {
  it('estimates completion from the stages', () => {
    expect(jobPercent(job({ stages: ['plan', 'voice'] }))).toBe(13) // 2 of 16 steps (5 hooks)
    expect(jobPercent(job({ stages: ['plan', 'voice', 'clips', 'edit', 'variants', 'render: hook 1 (1/1)'] }))).toBe(75)
    expect(jobPercent(job({ status: 'done' }))).toBe(100)
  })

  it('polls until done, then links to the run', async () => {
    let calls = 0
    mockApi(() => {
      calls += 1
      return calls === 1
        ? { json: job({ stages: ['plan: writing the script'], stage: 'plan: writing the script' }) }
        : { json: job({ status: 'done', stages: ['plan: writing the script', 'done'], run: '20261204-r1' }) }
    })
    renderWithApp(<JobProgress jobId="j1" />)
    expect(await screen.findByText(/plan: writing the script/)).toBeInTheDocument()
    const link = await screen.findByRole('link', { name: 'Review the ads →' }, { timeout: 4000 })
    expect(link).toHaveAttribute('href', '/runs/20261204-r1')
  })

  it('shows the error when a run fails', async () => {
    mockApi(() => ({ json: job({ status: 'failed', error: 'LLMError: out of credits' }) }))
    renderWithApp(<JobProgress jobId="j1" />)
    expect(await screen.findByText('LLMError: out of credits')).toBeInTheDocument()
  })
})
