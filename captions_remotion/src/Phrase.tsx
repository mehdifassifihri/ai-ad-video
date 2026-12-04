import { Easing, interpolate, useCurrentFrame } from 'remotion';
import type { OverlayLine, OverlayPhrase, OverlayProps, OverlayWord } from './types';

const POP_FRAMES = 4; // ~130 ms scale/blur pop-in per word
const FADE_OUT_FRAMES = 3;
const STRIKE_FRAMES = 8;
const ease = Easing.out(Easing.cubic);

function hexAlpha(hex: string, alpha: number): string {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

function Word({ word, frame, style }: { word: OverlayWord; frame: number; style: OverlayProps }) {
  const p = interpolate(frame, [word.reveal, word.reveal + POP_FRAMES], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: ease,
  });
  const color = word.accent ? style.accent_color : style.text_color;
  const glow = word.accent ? style.accent_color : style.glow_color;
  return (
    <span
      style={{
        position: 'absolute',
        left: word.x,
        top: 0,
        color,
        opacity: p,
        transform: `scale(${0.85 + 0.15 * p})`,
        transformOrigin: '50% 70%',
        filter: p < 1 ? `blur(${(1 - p) * 8}px)` : undefined,
        textShadow: `0 0 ${style.glow_px}px ${hexAlpha(glow, 0.55)}, 0 0 ${Math.round(style.glow_px / 3)}px ${hexAlpha(glow, 0.35)}, 0 2px 10px rgba(0, 0, 0, 0.25)`,
      }}
    >
      {word.text}
    </span>
  );
}

function Strike({ line, start, frame, color }: { line: OverlayLine; start: number; frame: number; color: string }) {
  const p = interpolate(frame, [start, start + STRIKE_FRAMES], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: ease,
  });
  const thickness = Math.max(6, Math.round(line.size * 0.06));
  return (
    <div
      style={{
        position: 'absolute',
        left: -line.width * 0.04,
        top: line.height * 0.4 - thickness / 2,
        width: line.width * 1.08,
        height: thickness,
        borderRadius: thickness,
        background: color,
        boxShadow: `0 0 12px ${hexAlpha(color, 0.6)}`,
        transform: `rotate(5deg) scaleX(${p})`,
        transformOrigin: '0% 50%',
      }}
    />
  );
}

export function Phrase({ phrase, style, fontFamily }: { phrase: OverlayPhrase; style: OverlayProps; fontFamily: string }) {
  const frame = useCurrentFrame();
  if (frame < phrase.from_frame || frame >= phrase.to_frame) return null;
  const opacity = interpolate(frame, [phrase.to_frame - FADE_OUT_FRAMES, phrase.to_frame], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  return (
    <div style={{ position: 'absolute', inset: 0, opacity }}>
      {phrase.lines.map((line, i) => (
        <div
          key={i}
          style={{
            position: 'absolute',
            left: line.x,
            top: line.top,
            width: line.width,
            height: line.height,
            fontFamily,
            fontSize: line.size,
            fontWeight: line.weight,
            lineHeight: `${line.height}px`,
            letterSpacing: `${style.tracking_em}em`,
            whiteSpace: 'nowrap',
          }}
        >
          {line.words.map((w, k) => <Word key={k} word={w} frame={frame} style={style} />)}
          {phrase.strike_line === i && phrase.strike_frame !== null && (
            <Strike line={line} start={phrase.strike_frame} frame={frame} color={style.strike_color} />
          )}
        </div>
      ))}
    </div>
  );
}
