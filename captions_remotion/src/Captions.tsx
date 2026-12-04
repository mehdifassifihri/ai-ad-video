import { AbsoluteFill } from 'remotion';
import { fontFamily } from './font';
import { Phrase } from './Phrase';
import type { OverlayProps } from './types';

// Captions only, on a transparent background: FFmpeg overlays this on the edited video.
export function Captions(props: OverlayProps) {
  return (
    <AbsoluteFill style={{ backgroundColor: 'transparent' }}>
      {props.phrases.map((p) => <Phrase key={p.id} phrase={p} style={props} fontFamily={fontFamily} />)}
    </AbsoluteFill>
  );
}
