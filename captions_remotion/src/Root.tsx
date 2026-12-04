import { Composition } from 'remotion';
import { Captions } from './Captions';
import { sampleProps } from './sample';
import type { OverlayProps } from './types';

export function RemotionRoot() {
  return (
    <Composition
      id="Captions"
      component={Captions}
      width={1080}
      height={1920}
      fps={30}
      durationInFrames={sampleProps.duration_frames}
      defaultProps={sampleProps}
      calculateMetadata={({ props }: { props: OverlayProps }) => ({
        durationInFrames: props.duration_frames,
        width: props.width,
        height: props.height,
        fps: props.fps,
      })}
    />
  );
}
