import { useState, type ReactNode } from 'react'
import { ApiError, type Brief, type Meta } from '../api/client'
import { EMPTY_BRIEF } from '../lib/brief'

type Props = {
  meta: Meta | undefined
  onSubmit: (brief: Brief, quickPreview: boolean) => Promise<unknown>
}

/** Brief form; field errors from the API (422) are shown next to their fields. */
const CAPTION_STYLE_LABELS: Record<string, string> = {
  hormozi: 'Hormozi (bold word-by-word)',
  kinetic_stack: 'Kinetic stack (stacked phrases)',
}

export function BriefForm({ meta, onSubmit }: Props) {
  const [brief, setBrief] = useState<Brief>(EMPTY_BRIEF)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [formError, setFormError] = useState('')
  const [confirming, setConfirming] = useState(false)
  const [quick, setQuick] = useState(false)
  const [busy, setBusy] = useState(false)
  const set = <K extends keyof Brief>(key: K, value: Brief[K]) => setBrief((b) => ({ ...b, [key]: value }))

  const submit = async () => {
    setBusy(true)
    setErrors({})
    setFormError('')
    try {
      await onSubmit(brief, quick)
    } catch (err) {
      setConfirming(false)
      if (err instanceof ApiError && err.fields.length) {
        setErrors(Object.fromEntries(err.fields.map((f) => [String(f.loc.at(-1)), f.msg])))
      } else {
        setFormError(err instanceof Error ? err.message : String(err))
      }
    } finally {
      setBusy(false)
    }
  }

  const field = (key: string, label: string, input: ReactNode, hint?: string) => (
    <label className="block">
      <span className="label">{label}</span>
      {input}
      {hint && !errors[key] && <span className="mt-1 block text-xs text-zinc-500">{hint}</span>}
      {errors[key] && <span className="mt-1 block text-xs text-red-400" role="alert">{errors[key]}</span>}
    </label>
  )

  return (
    <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); setConfirming(true) }}>
      {meta && meta.examples.length > 0 && (
        <div className="flex items-center gap-2">
          <span className="text-sm text-zinc-400">Start from an example:</span>
          {meta.examples.map((ex) => (
            <button key={ex.name} type="button" className="btn-ghost"
              onClick={() => { setBrief({ ...EMPTY_BRIEF, ...ex.brief }); setErrors({}) }}>
              {ex.name.replace(/_/g, ' ')}
            </button>
          ))}
        </div>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        {field('product', 'Product', <input className="field" value={brief.product} onChange={(e) => set('product', e.target.value)} placeholder="Stride One running shoe" />)}
        {field('brand', 'Brand', <input className="field" value={brief.brand} onChange={(e) => set('brand', e.target.value)} placeholder="Stride" />, 'used to scope brand rules')}
      </div>
      {field('angle', 'Angle', <textarea className="field" rows={3} value={brief.angle} onChange={(e) => set('angle', e.target.value)} placeholder="The problem, the promise, the proof…" />)}
      <div className="grid gap-4 sm:grid-cols-3">
        {field('format', 'Format', (
          <select className="field" value={brief.format} onChange={(e) => set('format', e.target.value as Brief['format'])}>
            {(meta?.formats ?? ['vo_broll', 'ai_ugc']).map((f) => <option key={f} value={f}>{f}</option>)}
          </select>
        ))}
        {field('target_length_s', `Length: ${brief.target_length_s} s`, (
          <input type="range" min={10} max={60} step={5} className="w-full accent-brand-400"
            value={brief.target_length_s} onChange={(e) => set('target_length_s', Number(e.target.value))} />
        ))}
        {field('music_mood', 'Music mood', (
          <select className="field" value={brief.music_mood} onChange={(e) => set('music_mood', e.target.value)}>
            {(meta?.music_moods ?? ['upbeat']).map((m) => <option key={m}>{m}</option>)}
          </select>
        ))}
      </div>
      {field('caption_style', 'Caption style', (
        <select className="field" value={brief.caption_style ?? ''}
          onChange={(e) => set('caption_style', (e.target.value || null) as Brief['caption_style'])}>
          <option value="">Profile default (hormozi)</option>
          {(meta?.caption_styles ?? ['hormozi', 'kinetic_stack']).map((c) => (
            <option key={c} value={c}>{CAPTION_STYLE_LABELS[c] ?? c}</option>
          ))}
        </select>
      ), 'hormozi: bold word-by-word · kinetic stack: stacked phrases with one big word')}
      {field('cta', 'Call to action', <input className="field" value={brief.cta} onChange={(e) => set('cta', e.target.value)} placeholder="Tap the link and get yours today" />)}
      {field('product_terms', 'Product terms', (
        <input className="field" value={(brief.product_terms ?? []).join(', ')}
          onChange={(e) => set('product_terms', e.target.value.split(',').map((t) => t.trim()).filter(Boolean))}
          placeholder="Stride One" />
      ), 'spoken words that should land on a product shot, comma-separated')}
      {field('brand_notes', 'Brand notes', <textarea className="field" rows={2} value={brief.brand_notes} onChange={(e) => set('brand_notes', e.target.value)} placeholder="Tone, words to use or avoid, claims not allowed" />)}

      {formError && <p className="rounded-lg bg-red-950 p-3 text-sm text-red-300" role="alert">{formError}</p>}

      {confirming ? (
        <div className="card space-y-3 border-brand-400/40 p-4">
          <p className="text-sm">
            This writes the script with your LLM and voices it with your voice provider
            ({meta?.providers.llm ?? 'LLM'} + {meta?.providers.voice ?? 'voice'}): it uses your credits.
          </p>
          <label className="flex items-center gap-2 text-sm text-zinc-300">
            <input type="checkbox" checked={quick} onChange={(e) => setQuick(e.target.checked)} />
            Quick preview: render only hook 1 (the other 4 can be rendered later)
          </label>
          <div className="flex gap-2">
            <button type="button" className="btn-primary" disabled={busy} onClick={submit}>
              {busy ? 'Starting…' : 'Yes, make the ads'}
            </button>
            <button type="button" className="btn-ghost" onClick={() => setConfirming(false)}>Cancel</button>
          </div>
        </div>
      ) : (
        <button type="submit" className="btn-primary px-5 py-2">Make 5 ads</button>
      )}
    </form>
  )
}
