import React from 'react';
import type { Scene, Timeline } from './types';
import { clamp01, easeOutCubic } from './theme';

export function sceneAt(timeline: Timeline, frame: number): Scene | null {
  for (const s of timeline.scenes) {
    if (frame >= s.startFrame && frame < s.endFrame) return s;
  }
  return null;
}

/** Thin progress bar + story title chip in the top safe area. */
export const Hud: React.FC<{ timeline: Timeline; frame: number }> = ({ timeline, frame }) => {
  const scene = sceneAt(timeline, frame);
  if (!scene) return null;
  const local = frame - scene.startFrame;
  const inK = easeOutCubic(clamp01(local / 9));
  const remaining = scene.endFrame - frame;
  const outK = clamp01(remaining / 5);
  const total = timeline.durationInFrames;
  const progress = clamp01(frame / Math.max(1, total - 1));

  return (
    <>
      {/* progress bar */}
      <div style={{ position: 'absolute', top: 0, left: 0, right: 0, height: 8, background: 'rgba(11,10,20,0.45)' }}>
        <div
          style={{
            width: `${progress * 100}%`,
            height: '100%',
            background: 'linear-gradient(90deg, #FF5C7A 0%, #FFB020 55%, #FFE14D 100%)',
            boxShadow: '0 0 12px rgba(255,200,60,0.7)',
          }}
        />
      </div>

      <div
        style={{
          position: 'absolute',
          top: 78,
          left: 44,
          right: 44,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'flex-start',
          gap: 10,
          opacity: outK,
          transform: `translateX(${(1 - inK) * -70}px)`,
        }}
      >
        <div style={{ display: 'flex', flexDirection: 'row', alignItems: 'center', gap: 14 }}>
          <div
            style={{
              display: 'flex',
              flexDirection: 'row',
              alignItems: 'center',
              gap: 10,
              background: '#FFD018',
              color: '#170A24',
              fontFamily: '"Montserrat", sans-serif',
              fontWeight: 900,
              fontSize: 24,
              letterSpacing: 2.5,
              padding: '8px 18px 7px 16px',
              borderRadius: 999,
              boxShadow: '0 5px 0 rgba(10,4,18,0.55)',
            }}
          >
            <span style={{ width: 12, height: 12, borderRadius: 6, background: '#E63946', display: 'inline-block' }} />
            TODAY&apos;S STORY
          </div>
          <div
            style={{
              fontFamily: '"Montserrat", sans-serif',
              fontWeight: 900,
              fontSize: 24,
              letterSpacing: 1.5,
              color: '#FFF4DC',
              background: 'rgba(11,10,20,0.55)',
              padding: '8px 16px 7px 16px',
              borderRadius: 999,
              border: '2px solid rgba(255,244,220,0.28)',
            }}
          >
            {String(scene.index + 1).padStart(2, '0')} / {String(timeline.scenes.length).padStart(2, '0')}
          </div>
        </div>
        <div
          style={{
            fontFamily: '"Baloo 2", "Montserrat", sans-serif',
            fontWeight: 800,
            fontSize: 58,
            lineHeight: 1,
            color: '#FFF4DC',
            WebkitTextStroke: '7px #170A24',
            paintOrder: 'stroke fill',
            textShadow: '0 6px 0 rgba(10,4,18,0.6)',
            maxWidth: 940,
            whiteSpace: 'nowrap',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
          }}
        >
          {timeline.title}
        </div>
      </div>
    </>
  );
};

const WIPE_COLORS: [string, string][] = [
  ['#FF5C7A', '#FFB020'],
  ['#2B47D6', '#54B8FF'],
  ['#12B5A5', '#7CF2D4'],
  ['#7A1230', '#FF6B1A'],
  ['#5B2A86', '#FF8FCB'],
  ['#FF8A1A', '#FFE14D'],
];

const WIPE_FRAMES = 9;

/** Coloured diagonal wipe that covers each scene change and slides away. */
export const SceneWipe: React.FC<{ timeline: Timeline; frame: number }> = ({ timeline, frame }) => {
  let active: { scene: Scene; age: number } | null = null;
  for (const s of timeline.scenes) {
    const age = frame - s.startFrame;
    if (s.index > 0 && age >= 0 && age < WIPE_FRAMES) {
      active = { scene: s, age };
      break;
    }
  }
  if (!active) return null;
  const { scene, age } = active;
  const k = easeOutCubic((age + 1) / (WIPE_FRAMES + 1));
  const [c1, c2] = WIPE_COLORS[scene.index % WIPE_COLORS.length];
  return (
    <div style={{ position: 'absolute', inset: 0, overflow: 'hidden', pointerEvents: 'none' }}>
      <div
        style={{
          position: 'absolute',
          top: -80,
          bottom: -80,
          left: `${-30 + k * 160}%`,
          width: '150%',
          background: `linear-gradient(115deg, ${c1} 0%, ${c2} 62%, #FFF4DC 100%)`,
          transform: 'skewX(-14deg)',
          boxShadow: '0 0 80px rgba(0,0,0,0.35)',
        }}
      />
    </div>
  );
};

/** Subtle warm flash on interior camera cuts so every angle change feels intentional. */
export const ShotFlash: React.FC<{ frame: number; cuts: number[] }> = ({ frame, cuts }) => {
  let hit = -1;
  for (const c of cuts) {
    const age = frame - c;
    if (age >= 0 && age <= 2 && c !== 0) hit = age;
  }
  if (hit < 0) return null;
  return <div style={{ position: 'absolute', inset: 0, background: '#FFF7E0', opacity: hit === 0 ? 0.16 : 0.05, pointerEvents: 'none' }} />;
};

export const Vignette: React.FC = () => (
  <div
    style={{
      position: 'absolute',
      inset: 0,
      background: 'radial-gradient(ellipse 78% 62% at 50% 44%, rgba(0,0,0,0) 52%, rgba(12,4,26,0.42) 100%)',
      pointerEvents: 'none',
    }}
  />
);
