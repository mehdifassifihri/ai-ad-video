// Mirrors adforge/render/kinetic.py OverlayProps. Python does all layout; this only draws.

export type OverlayWord = {
  text: string;
  x: number; // px from the line's left edge
  reveal: number; // frame the word pops in
  accent: boolean;
};

export type OverlayLine = {
  role: 'small' | 'emphasis';
  size: number;
  weight: number;
  x: number;
  top: number;
  height: number;
  width: number;
  words: OverlayWord[];
};

export type OverlayPhrase = {
  id: number;
  from_frame: number;
  to_frame: number; // exclusive
  lines: OverlayLine[];
  strike_line: number | null;
  strike_frame: number | null;
};

export type OverlayProps = {
  width: number;
  height: number;
  fps: number;
  duration_frames: number;
  font_family: string;
  tracking_em: number;
  text_color: string;
  glow_color: string;
  glow_px: number;
  accent_color: string;
  strike_color: string;
  phrases: OverlayPhrase[];
};
