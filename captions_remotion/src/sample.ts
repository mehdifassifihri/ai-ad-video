import type { OverlayProps } from './types';

// A small hand-made recipe for `npm run studio` / `npm run render:sample` (real ones come from
// adforge: <variant>.captions_props.json).
export const sampleProps: OverlayProps = {
  width: 1080,
  height: 1920,
  fps: 30,
  duration_frames: 90,
  font_family: 'Inter Tight',
  tracking_em: -0.03,
  text_color: '#FFFFFF',
  glow_color: '#FFFFFF',
  glow_px: 24,
  accent_color: '#C6FF3D',
  strike_color: '#FF2D2D',
  phrases: [
    {
      id: 0,
      from_frame: 0,
      to_frame: 90,
      strike_line: 1,
      strike_frame: 20,
      lines: [
        { role: 'small', size: 64, weight: 700, x: 400, top: 830, height: 55, width: 150, words: [{ text: 'your', x: 0, reveal: 0, accent: false }] },
        { role: 'emphasis', size: 147, weight: 800, x: 280, top: 885, height: 126, width: 560, words: [{ text: 'content', x: 0, reveal: 10, accent: true }] },
        { role: 'small', size: 64, weight: 700, x: 520, top: 1011, height: 55, width: 260, words: [{ text: 'is', x: 0, reveal: 30, accent: false }, { text: 'failing', x: 60, reveal: 38, accent: false }] },
      ],
    },
  ],
};
