import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { ApiError, type Meta } from '../api/client'
import { renderWithApp } from '../test/utils'
import { BriefForm } from './BriefForm'

const meta: Meta = {
  formats: ['vo_broll', 'ai_ugc'],
  music_moods: ['energetic', 'upbeat'],
  caption_styles: ['hormozi', 'kinetic_stack'],
  providers: { llm: 'openai', llm_ready: true, voice: 'elevenlabs', voice_ready: true },
  examples: [{ name: 'running_shoe', brief: {
    product: 'Stride One running shoe', brand: 'Stride', angle: 'Light shoes', format: 'vo_broll',
    target_length_s: 30, cta: 'Tap the link', brand_notes: '', product_terms: ['Stride One'],
    music_mood: 'upbeat', product_reference_images: [] } }],
}

describe('BriefForm', () => {
  it('loads an example and submits it after confirming', async () => {
    const onSubmit = vi.fn(async () => {})
    renderWithApp(<BriefForm meta={meta} onSubmit={onSubmit} />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'running shoe' }))
    expect(screen.getByDisplayValue('Stride One running shoe')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Make 5 ads' }))
    expect(screen.getByText(/uses your credits/)).toBeInTheDocument()
    await user.click(screen.getByLabelText(/Quick preview/))
    await user.click(screen.getByRole('button', { name: 'Yes, make the ads' }))
    expect(onSubmit).toHaveBeenCalledWith(expect.objectContaining({ product: 'Stride One running shoe', cta: 'Tap the link' }), true)
  })

  it('sends the chosen caption style (empty = profile default)', async () => {
    const onSubmit = vi.fn(async () => {})
    renderWithApp(<BriefForm meta={meta} onSubmit={onSubmit} />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'running shoe' }))
    const select = screen.getByLabelText(/Caption style/)
    expect(select).toHaveValue('')
    await user.selectOptions(select, 'kinetic_stack')
    await user.click(screen.getByRole('button', { name: 'Make 5 ads' }))
    await user.click(screen.getByRole('button', { name: 'Yes, make the ads' }))
    expect(onSubmit).toHaveBeenCalledWith(expect.objectContaining({ caption_style: 'kinetic_stack' }), false)
  })

  it('shows field errors from the API next to their fields', async () => {
    const onSubmit = vi.fn(async () => {
      throw new ApiError(422, 'invalid', [
        { loc: ['body', 'brief', 'cta'], msg: 'String should have at least 1 character' },
        { loc: ['body', 'brief', 'target_length_s'], msg: 'Input should be less than or equal to 60' },
      ])
    })
    renderWithApp(<BriefForm meta={meta} onSubmit={onSubmit} />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Make 5 ads' }))
    await user.click(screen.getByRole('button', { name: 'Yes, make the ads' }))
    const alerts = await screen.findAllByRole('alert')
    expect(alerts.map((a) => a.textContent)).toEqual([
      'Input should be less than or equal to 60',
      'String should have at least 1 character',
    ])
  })
})
