import React from 'react';
import type { Caption, Timeline } from './types';
import { clamp01 } from './theme';

const INK = '#170A24';

function pickCaption(captions: Caption[], t: number): Caption | null {
  let best: Caption | null = null;
  for (const c of captions) {
    // Small lead-in so the phrase appears right as the first syllable lands, and a
    // short hold after the last word so it never flickers away mid-blink.
    if (t >= c.start - 0.05 && t <= c.end + 0.14) {
      if (!best || c.start > best.start) best = c;
    }
  }
  return best;
}

function fontSizeFor(text: string): number {
  const n = text.length;
  if (n <= 12) return 96;
  if (n <= 18) return 88;
  if (n <= 24) return 80;
  return 72;
}

export const Captions: React.FC<{ timeline: Timeline; frame: number; fps: number }> = ({ timeline, frame, fps }) => {
  const t = frame / fps;
  const cap = pickCaption(timeline.captions, t);
  if (!cap || frame >= timeline.endCard.startFrame - 1) return null;

  const capAge = (t - (cap.start - 0.05)) * fps; // frames since phrase appeared
  const popIn = 1 - Math.pow(1 - clamp01(capAge / 5), 3);
  const containerScale = 0.9 + 0.1 * popIn;
  const fontSize = fontSizeFor(cap.text);

  let activeIdx = -1;
  for (let i = 0; i < cap.words.length; i++) {
    const w = cap.words[i];
    if (t >= w.start - 0.02 && t <= w.end + 0.03) activeIdx = i;
  }

  return (
    <div
      style={{
        position: 'absolute',
        left: 56,
        right: 56,
        top: 1250,
        height: 330,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        pointerEvents: 'none',
      }}
    >
      <div
        style={{
          fontFamily: '"Montserrat", "Baloo 2", sans-serif',
          fontWeight: 900,
          fontSize,
          lineHeight: 1.04,
          letterSpacing: 0.5,
          textAlign: 'center',
          textTransform: 'uppercase',
          color: '#FFFFFF',
          WebkitTextStroke: `${Math.round(fontSize * 0.115)}px ${INK}`,
          paintOrder: 'stroke fill',
          textShadow: `0 ${Math.round(fontSize * 0.075)}px 0 rgba(10,4,18,0.85), 0 0 26px rgba(0,0,0,0.55)`,
          transform: `scale(${containerScale}) rotate(${-1.2 + (cap.sceneIndex % 3)}deg)`,
          transformOrigin: 'center center',
          maxWidth: 950,
          opacity: clamp01(capAge / 2),
        }}
      >
        {cap.words.map((w, i) => {
          const isActive = i === activeIdx;
          const ageFrames = (t - w.start) * fps;
          const wordPop = isActive ? 1 + 0.12 * Math.max(0, 1 - Math.max(0, ageFrames) / 4) : 1;
          const color = isActive ? '#FFF06A' : w.highlight ? '#FFD018' : '#FFFFFF';
          return (
            <span
              key={i}
              style={{
                display: 'inline-block',
                color,
                transform: `scale(${wordPop}) translateY(${isActive ? -4 : 0}px)`,
                marginRight: '0.24em',
                textShadow: isActive
                  ? `0 ${Math.round(fontSize * 0.075)}px 0 rgba(10,4,18,0.85), 0 0 18px rgba(255,225,80,0.55)`
                  : undefined,
              }}
            >
              {w.text}
            </span>
          );
        })}
      </div>
    </div>
  );
};
