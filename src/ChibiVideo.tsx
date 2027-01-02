import React, { useEffect, useMemo, useState } from 'react';
import { AbsoluteFill, Audio, continueRender, delayRender, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import { ThreeCanvas } from '@remotion/three';
import type { Timeline } from './types';
import { Stage } from './three/Stage';
import { Captions } from './Captions';
import { Hud, SceneWipe, ShotFlash, Vignette } from './Overlays';
import { EndCard } from './EndCard';
import { cutFrames } from './shots';

export type ChibiVideoProps = {
  timeline: Timeline | null;
};

/** Blocks the render until the display + caption webfonts are ready for canvas text. */
function useFontsReady(): boolean {
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const handle = delayRender('Loading Montserrat and Baloo 2 fonts');
    const load = async () => {
      try {
        await Promise.all([
          document.fonts.load('900 80px Montserrat'),
          document.fonts.load('800 80px Montserrat'),
          document.fonts.load('800 80px "Baloo 2"'),
          document.fonts.ready,
        ]);
      } catch {
        // Fall back to system fonts rather than blocking the render forever.
      }
      setReady(true);
      continueRender(handle);
    };
    void load();
  }, []);
  return ready;
}

export const ChibiVideo: React.FC<ChibiVideoProps> = ({ timeline }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  useFontsReady();
  const cuts = useMemo(() => (timeline ? cutFrames(timeline) : []), [timeline]);

  if (!timeline) {
    return <AbsoluteFill style={{ backgroundColor: '#0B0A14' }} />;
  }

  const inEndCard = frame >= timeline.endCard.startFrame;

  return (
    <AbsoluteFill style={{ backgroundColor: '#0B0A14' }}>
      {inEndCard ? (
        <EndCard timeline={timeline} frame={frame} />
      ) : (
        <>
          <AbsoluteFill>
            <ThreeCanvas
              width={width}
              height={height}
              shadows="soft"
              dpr={timeline.renderScale ?? 1}
              gl={{ antialias: true, powerPreference: 'high-performance' }}
              camera={{ fov: 36, near: 0.1, far: 90, position: [0, 1.7, 8] }}
              style={{ position: 'absolute', top: 0, left: 0 }}
            >
              <Stage timeline={timeline} frame={frame} />
            </ThreeCanvas>
          </AbsoluteFill>
          <Vignette />
          <SceneWipe timeline={timeline} frame={frame} />
          <ShotFlash frame={frame} cuts={cuts} />
          <Captions timeline={timeline} frame={frame} fps={fps} />
          <Hud timeline={timeline} frame={frame} />
        </>
      )}
      {timeline.audioSrc ? <Audio src={staticFile(timeline.audioSrc)} /> : null}
    </AbsoluteFill>
  );
};
