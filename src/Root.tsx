import React from 'react';
import { Composition } from 'remotion';
import { ChibiVideo, type ChibiVideoProps } from './ChibiVideo';
import { ChibiSmoke } from './ChibiSmoke';

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="ChibiVideo"
        component={ChibiVideo}
        durationInFrames={30}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={{ timeline: null } satisfies ChibiVideoProps}
        calculateMetadata={({ props }) => {
          const timeline = props.timeline;
          if (!timeline) return { durationInFrames: 30, fps: 30, width: 1080, height: 1920 };
          return {
            durationInFrames: timeline.durationInFrames,
            fps: timeline.fps,
            width: timeline.width,
            height: timeline.height,
          };
        }}
      />
      <Composition id="ChibiSmoke" component={ChibiSmoke} durationInFrames={150} fps={30} width={1080} height={1920} />
    </>
  );
};
