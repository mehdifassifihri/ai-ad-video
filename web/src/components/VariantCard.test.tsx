import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { variant } from '../test/fixtures'
import { mockApi, renderWithApp } from '../test/utils'
import { VariantCard } from './VariantCard'

describe('VariantCard', () => {
  it('shows the QA status and the failed check', () => {
    mockApi(() => ({ json: {} }))
    renderWithApp(<VariantCard run="r1" variant={variant()} />)
    expect(screen.getByText('Needs attention')).toBeInTheDocument()
    expect(screen.getByText(/caption 'Strive' but heard 'stride'/)).toBeInTheDocument()
    expect(screen.getByText('“Heavy shoes cost you miles.”')).toBeInTheDocument()
  })

  it('asks before approving an ad QA flagged, then approves with force', async () => {
    const fetch = mockApi((url, body) => {
      if (url.endsWith('/approve') && !(body as { force: boolean }).force)
        return { status: 409, json: { detail: 'QA says this ad needs attention; approve anyway?' } }
      return { json: { export: 'stride_x_h2.mp4', folder: '/exports' } }
    })
    renderWithApp(<VariantCard run="r1" variant={variant()} />)
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Note for hook 2'), 'great hook')
    await user.click(screen.getByRole('button', { name: 'Approve' }))
    await user.click(await screen.findByRole('button', { name: 'Approve anyway' }))
    expect(await screen.findByText('Approved → exports/stride_x_h2.mp4')).toBeInTheDocument()
    const calls = fetch.mock.calls.filter(([url]) => String(url).endsWith('/approve'))
    expect(calls.map(([, init]) => JSON.parse(String(init?.body)))).toEqual([
      { note: 'great hook', force: false },
      { note: 'great hook', force: true },
    ])
    expect(String(calls[0][0])).toBe('/api/runs/r1/variants/2/approve')
  })

  it('turns a note into a proposed rule and saves it', async () => {
    const fetch = mockApi((url, body) => {
      if (url === '/api/rules/propose')
        return { json: { rule: { scope: 'format', scope_value: 'vo_broll', rule_text: 'Set the caption font size to 103 px.',
          applies_to: ['style'], style_changes: { 'captions.font_size': 103 }, active: true, created_at: '', source_run: 'r1' },
          before: { 'captions.font_size': 86 } } }
      if (url === '/api/rules') return { json: { ...(body as object), id: 7 } }
      return { json: {} }
    })
    renderWithApp(<VariantCard run="r1" variant={variant()} />)
    const user = userEvent.setup()
    expect(screen.getByRole('button', { name: 'Note → rule' })).toBeDisabled()
    await user.type(screen.getByLabelText('Note for hook 2'), 'captions too small')
    await user.click(screen.getByRole('button', { name: 'Note → rule' }))
    const dialog = await screen.findByRole('dialog', { name: 'Proposed rule' })
    expect(dialog).toHaveTextContent('captions.font_size: 86 → 103')
    await user.click(screen.getByRole('button', { name: 'Save rule' }))
    expect(await screen.findByText(/Saved rule #7/)).toBeInTheDocument()
    const saved = fetch.mock.calls.find(([url]) => url === '/api/rules')!
    expect(JSON.parse(String(saved[1]?.body)).style_changes).toEqual({ 'captions.font_size': 103 })
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('has no review buttons when the hook was not rendered', () => {
    mockApi(() => ({ json: {} }))
    renderWithApp(<VariantCard run="r1" variant={variant({ video_url: null, qa: null })} />)
    expect(screen.getByText('not rendered')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
  })
})
