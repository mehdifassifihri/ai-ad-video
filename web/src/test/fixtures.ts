import type { Variant } from '../api/client'

export const variant = (over: Partial<Variant> = {}): Variant => ({
  index: 2,
  hook: 'Heavy shoes cost you miles.',
  angle: 'bold_claim',
  video_url: '/media/runs/r1/variants/hook_2.mp4',
  poster_url: '/api/runs/r1/variants/2/poster.jpg',
  duration: 19.3,
  decision: '',
  qa: {
    video: 'hook_2.mp4',
    status: 'needs_attention',
    fixes: [],
    items: [
      { check: 'loudness', passed: true, severity: 'critical', detail: '-14.1 LUFS', timestamp: null, skipped: false },
      { check: 'captions_match', passed: false, severity: 'critical',
        detail: "5.10 s: caption 'Strive' but heard 'stride'", timestamp: 5.1, skipped: false },
    ],
  },
  ...over,
})
